"""Optional offline jersey OCR with temporal consensus and abstention.

Numbers belong to a tracked athlete only after independent source frames agree.
A single confident digit from a folded jersey is not an identity observation.
"""
from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import contextmanager
import os
import csv
import io
import shutil
import subprocess
import sys
import json
import base64
import hashlib
import tempfile
import select
import time
from pathlib import Path


def consensus(readings, minimum_frames=3):
    import math
    votes=defaultdict(dict)
    for reading in readings:
        number=int(reading["number"]); confidence=float(reading["confidence"])
        if not 0 <= number <= 99 or not math.isfinite(confidence) or not .65 <= confidence <= 1:
            continue
        frame=int(reading["frame"])
        votes[number][frame]=max(confidence,votes[number].get(frame,0))
    scores=sorted(((sum(v.values()),n,len(v)) for n,v in votes.items()),reverse=True)
    if not scores:
        return None
    score,number,count=scores[0];other=sum(s for s,_,_ in scores[1:])
    if count<minimum_frames or score/(score+other)<.8:
        return None
    return {"number":number,"confidence":round(score/(score+other),3),"frames":count}


def native_binary(cache_dir):
    bundled=os.environ.get("HINDSIGHT_JERSEY_OCR")
    if bundled and Path(bundled).is_file():return Path(bundled)
    if sys.platform!="darwin" or not shutil.which("swiftc"):
        return None
    source=Path(__file__).with_name("ocr")/"JerseyOCR.swift"
    key=hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    cache=Path(cache_dir);cache.mkdir(parents=True,exist_ok=True)
    binary=cache/f"jersey-ocr-{key}"
    if not binary.is_file():
        try:
            modules=Path(tempfile.gettempdir())/"gridiron-swift-modules"
            result=subprocess.run([shutil.which("swiftc"),"-O","-module-cache-path",str(modules),
                str(source),"-o",str(binary)],capture_output=True,timeout=90,check=False)
        except (OSError,subprocess.TimeoutExpired):
            return None
        if result.returncode:
            return None
    return binary


def _read_once(binary, payload):
    result = subprocess.run([str(binary)], input=payload, capture_output=True, timeout=10, check=False,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.stdout if result.returncode == 0 else b"[]"


class _VisionSession:
    """One line-delimited OCR worker per calibration, jersey or scoreboard pass."""

    # Windows select() accepts sockets only, not the child's stdio pipes.
    selectable = os.name == "posix"

    def __init__(self, binary):
        self.binary = binary
        self.worker = None
        self.legacy = False
        self.io = None

    def _blocking_exchange(self, payload):
        if payload:
            self.worker.stdin.write(payload)
            self.worker.stdin.flush()
        line = self.worker.stdout.readline(1024 * 1024)
        if not line.endswith(b"\n"):
            raise EOFError
        return line

    def _exchange(self, payload, timeout):
        if self.io is not None:
            try:
                return self.io.submit(self._blocking_exchange, payload).result(timeout=timeout)
            except FutureTimeout:
                # Unblock both a full input pipe and an unresponsive reader
                # before closing the buffered streams on the caller's thread.
                self.worker.kill()
                raise TimeoutError("OCR exchange timed out") from None
        # Full-width paint crops can exceed the pipe capacity. Bound both the
        # write and the complete response with the same per-image deadline.
        deadline = time.monotonic() + timeout
        writer, reader = self.worker.stdin, self.worker.stdout
        pending = memoryview(payload)
        while pending:
            if not select.select([], [writer], [], max(0, deadline-time.monotonic()))[1]:
                raise TimeoutError("OCR request timed out")
            pending = pending[os.write(writer.fileno(), pending):]
        response = bytearray()
        while not response.endswith(b"\n"):
            if not select.select([reader], [], [], max(0, deadline-time.monotonic()))[0]:
                raise TimeoutError("OCR response timed out")
            chunk = os.read(reader.fileno(), 65536)
            if not chunk:
                raise EOFError
            response.extend(chunk)
        return response

    def read(self, payload):
        if not self.legacy:
            try:
                if self.worker is None:
                    self.worker = subprocess.Popen(
                        [str(self.binary), "--stream"], stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        bufsize=0 if self.selectable else -1,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    )
                    if self.selectable:
                        os.set_blocking(self.worker.stdin.fileno(), False)
                    else:
                        self.io = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr-pipe")
                    if self._exchange(b"", 3).rstrip(b"\r\n") != b"jersey-ocr-v1":
                        raise ValueError("Unsupported OCR protocol")
                return self._exchange(payload + b"\n", 10)
            except (OSError, EOFError, ValueError):
                # Bundled helpers from older installs read a single PNG until
                # EOF. Retry the current image there, then avoid further probes.
                self.close()
                self.legacy = True
        return _read_once(self.binary, payload)

    def close(self):
        if self.worker is None:
            return
        if self.io is not None:
            self.io.shutdown(wait=True)
            self.io = None
        with self.worker as worker:
            worker.stdin.close()
            try:
                worker.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                worker.kill()
        self.worker = None


@contextmanager
def native_session(binary):
    """Start lazily, and reap the helper even after early success or cancellation."""
    if not binary or isinstance(binary, _VisionSession):
        yield binary
        return
    session = _VisionSession(binary)
    try:
        yield session
    finally:
        session.close()


def read_crop(crop, executable=None, native=None):
    import cv2
    import numpy as np

    executable=executable or shutil.which("tesseract")
    if (not executable and not native) or crop.size==0:
        return []
    crop=cv2.resize(crop,None,fx=max(1.,160/crop.shape[0]),fy=max(1.,160/crop.shape[0]))
    gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
    hsv=cv2.cvtColor(crop,cv2.COLOR_BGR2HSV)
    red=((hsv[:,:,0]<14)|(hsv[:,:,0]>166))&(hsv[:,:,1]>90)&(hsv[:,:,2]>65)
    variants=[crop if native else gray]
    if .015<red.mean()<.35:
        variants.append(np.where(red,0,255).astype(np.uint8))
    readings=[]
    for variant in variants:
        if native:
            ok,buffer=cv2.imencode(".png",variant)
            if ok:
                payload=json.dumps({"png":base64.b64encode(buffer).decode()}).encode()
                response=native.read(payload) if isinstance(native,_VisionSession) else _read_once(native,payload)
                try:
                    readings.extend(json.loads(response))
                except (ValueError,TypeError):
                    pass
            continue
        image=cv2.copyMakeBorder(variant,15,15,15,15,cv2.BORDER_CONSTANT,value=255)
        ok,buffer=cv2.imencode(".png",image)
        if not ok:
            continue
        result=subprocess.run([executable,"stdin","stdout","--psm","7","-c",
            "tessedit_char_whitelist=0123456789","tsv"],input=buffer.tobytes(),
            capture_output=True,timeout=8,check=False)
        for row in csv.DictReader(io.StringIO(result.stdout.decode(errors="replace")),delimiter="\t"):
            text=(row.get("text") or "").strip()
            if text.isdigit() and 1<=len(text)<=2:
                confidence=float(row["conf"])/100
                if confidence>=.65:
                    readings.append({"number":int(text),"confidence":confidence})
    return readings


def annotate(track,frames,boxes_by_frame,*,fps,max_crops=8,cache_dir=None,log=lambda *a:None):
    """Read clear crops anywhere in the play, then label the complete identity.

    This deliberately uses later frames too. It never changes identity associations
    merely because two OCR guesses happen to share a number.
    """
    native=native_binary(cache_dir) if cache_dir is not None else None
    with native_session(native) as engine:
        return _annotate(track,frames,boxes_by_frame,fps,max_crops,engine,log)


def _overlay_rows(samples):
    import numpy as np
    mask = np.zeros(90, dtype=bool)
    if len(samples) < 5:
        return mask
    spread = np.std([image for _, image in samples], axis=0).max(axis=2)
    if np.mean(spread > 12) < .23:
        return mask
    # Require a distinct horizontal strip, not a stationary field or sky.
    fixed = (spread < 6).mean(axis=1)
    for i in range(3, 87):
        if 18 < i < 68:
            continue
        if min(fixed[i:i+2]) > .38 and min(fixed[i-3], fixed[i+3]) < .18:
            mask[i:i+2] = True
    return mask


def _annotate(track,frames,boxes_by_frame,fps,max_crops,native,log):
    import cv2
    import numpy as np
    executable=shutil.which("tesseract")
    if not executable and not native:
        track.meta["jerseys"]={"available":False,"reason":"optional tesseract executable unavailable"}
        return {}
    candidates=defaultdict(list)
    # A score clock or down marker inside a moving player's box can give
    # three agreeing OCR hits. Find stationary bands on moving footage.
    samples=[]
    for frame,boxes in sorted(boxes_by_frame.items(), key=lambda item: int(item[0])):
        frame=int(frame)
        if frame not in frames:
            continue
        image=frames[frame];height,width=image.shape[:2]
        if len(samples)<12 and (not samples or frame-samples[-1][0]>=fps*.32):
            samples.append((frame,cv2.resize(image,(160,90))))
        for pid,box in boxes.items():
            x1,y1,x2,y2=map(float,box);w=x2-x1;h=y2-y1
            if h<65 or w<25 or x1<0 or y1<0 or x2>=width or y2>=height:
                continue
            xa,xb=int(x1+.1*w),int(x2-.1*w)
            ya,yb=int(y1+.18*h),int(y1+.6*h)
            crop=image[ya:yb,xa:xb]
            if crop.size==0:
                continue
            gray=cv2.cvtColor(crop,cv2.COLOR_BGR2GRAY)
            sharp=float(cv2.Laplacian(gray,cv2.CV_64F).var())
            # A view would pin the entire HD source frame until OCR finishes.
            tight=image[int(y1+.15*h):int(y1+.47*h),int(x1+.14*w):int(x2-.14*w)]
            candidates[pid].append((sharp*np.sqrt(w*h),frame,crop.copy(),tight.copy(),ya/height,yb/height))
    bands = _overlay_rows(samples)
    blocked = 0
    for pid, entries in candidates.items():
        keep = [(score, f, crop, tight) for score,f,crop,tight,a,b in entries
                if not bands[int(a*90):int(b*90)+1].any()]
        blocked += len(entries)-len(keep)
        candidates[pid] = keep
    candidates = {pid: entries for pid, entries in candidates.items() if entries}
    observations={};accepted={}
    def read_player(choices, engine):
        # A sharp but unreadable pre-snap pose must not consume every sample.
        # Reserve crops across the entire observed lifetime, including later backs.
        first=min(f for _,f,_,_ in choices);last=max(f for _,f,_,_ in choices)
        bins={}
        for choice in choices:
            bucket=min(max_crops-1,int((choice[1]-first)/max(1,last-first+1)*max_crops))
            if bucket not in bins or choice[0]>bins[bucket][0]:
                bins[bucket]=choice
        diverse=sorted(bins.values(),key=lambda r:r[0],reverse=True)
        remaining=sorted(choices,key=lambda r:r[0],reverse=True)
        selected=[]
        result=[]
        for _,frame,crop,tight in diverse+remaining:
            if any(abs(frame-f)<fps*.24 for f in selected):
                continue
            selected.append(frame)
            try:
                readings=read_crop(crop,executable,engine)
            except (OSError,subprocess.TimeoutExpired,ValueError):
                readings=[]
            result.extend({**r,"frame":frame} for r in readings)
            if len(selected)>=max_crops:
                break
        # When at least two frames agree but a competing read prevents
        # confirmation, seek independent nearby views of the same number.
        # Count at most one vote per frame and retain all competing reads.
        if result and consensus(result) is None:
            support=defaultdict(set)
            for reading in result:
                support[reading["number"]].add(reading["frame"])
            # Multiple plausible numbers can be nearby on a crowded line.
            # Give tied hypotheses equal access to the remaining crop budget.
            seen = {f for votes in support.values() if len(votes) >= 2 for f in votes}
            if seen:
                extra=0
                for _,frame,crop,tight in sorted(remaining, key=lambda v:min(abs(v[1]-f) for f in seen)):
                    if min(abs(frame-f) for f in seen) > fps*.65 or any(abs(frame-f)<fps*.095 for f in selected):
                        continue
                    selected.append(frame)
                    try:
                        readings=read_crop(crop,executable,engine)
                    except (OSError,subprocess.TimeoutExpired,ValueError):
                        readings=[]
                    result.extend({**r,"frame":frame} for r in readings)
                    extra+=1
                    if consensus(result) or extra>=6:
                        break
        if native and result and len({r["frame"] for r in result}) == 1:
            # A nameplate or the bottom of a folded jersey can look like
            # part of a digit. Retry just the upper chest on nearby views.
            seed = result[0]["frame"]
            nearby = sorted((item for item in remaining if 0 < abs(item[1]-seed) <= fps*.65
                             and item[3].shape[0] >= 34), key=lambda v:abs(v[1]-seed))
            for _,frame,_,tight in nearby[:4]:
                try:
                    readings=read_crop(tight,executable,engine)
                except (OSError,subprocess.TimeoutExpired,ValueError):
                    continue
                result.extend({**r,"frame":frame} for r in readings)
        return result

    # Keep one ordered stream per worker. A Vision process owns both pipes
    # for its lifetime. Never multiplex two crops into the same reader.
    if isinstance(native,_VisionSession) and len(candidates) >= 6 and os.environ.get("HINDSIGHT_SERIAL_TRACKING") != "1":
        from concurrent.futures import ThreadPoolExecutor
        rows = list(candidates.items())
        def second_stream():
            with native_session(native.binary) as other:
                return {pid:read_player(choices, other) for pid,choices in rows[1::2]}
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="hindsight-jersey") as pool:
            task = pool.submit(second_stream)
            seen = {pid:read_player(choices, native) for pid,choices in rows[::2]}
            seen.update(task.result())
            observations = {pid:seen[pid] for pid in candidates}
    else:
        observations = {pid:read_player(choices, native) for pid,choices in candidates.items()}

    for pid, readings in observations.items():
        result=consensus(readings)
        if result:
            accepted[pid]=result
    # Duplicate same-team claims are evidence of OCR/tracking ambiguity, not an
    # excuse to assign a made-up alternate jersey number to one of the players.
    claims=defaultdict(list)
    for pid,result in accepted.items():
        claims[track.roster[pid].team,result["number"]].append(pid)
    for pids in claims.values():
        if len(pids)>1:
            for pid in pids:
                accepted.pop(pid,None)
    for pid,result in accepted.items():
        track.roster[pid].num=result["number"]
    track.meta["jerseys"]={"available":True,"method":("Apple Vision" if native else "Tesseract")+"; agreement across at least three independent frames",
        "accepted":accepted,"observations":observations,"overlayCropsSkipped":blocked,"note":"OCR estimates; conflicting or unreadable jerseys remain unknown."}
    log(f"    jerseys: {len(accepted)}/{len(track.roster)} agreed across multiple frames")
    return accepted
