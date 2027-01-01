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

    if not native:
        executable=executable or shutil.which("tesseract")
    if (not executable and not native) or crop.size==0:
        return []
    crop=cv2.resize(crop,None,fx=max(1.,160/crop.shape[0]),fy=max(1.,160/crop.shape[0]))
    if native and crop.ndim==2:
        # Rectified panels already have a single contrast channel.
        variants=[crop]
    else:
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


def annotate(track,frames,boxes_by_frame,*,fps,max_crops=8,cache_dir=None,log=lambda *a:None,prepared=None):
    """Read clear crops anywhere in the play, then label the complete identity.

    This deliberately uses later frames too. It never changes identity associations
    merely because two OCR guesses happen to share a number.
    """
    native=native_binary(cache_dir) if cache_dir is not None else None
    if (native and sys.platform=="win32" and os.getenv("HINDSIGHT_CUDA")=="1"
            and os.getenv("HINDSIGHT_SERIAL_TRACKING")!="1" and len(boxes_by_frame)>=12
            and os.getenv("HINDSIGHT_PRIME_OCR","1")=="1"):
        # Overlap WinRT process startup with panel extraction. Each helper
        # belongs to just this job. No synthetic read is ever used as a vote.
        from contextlib import ExitStack
        import numpy as np
        blank = np.full((200,242),255,np.uint8)
        with ExitStack() as stack:
            readers = [stack.enter_context(native_session(native)) for _ in range(4)]
            warm = stack.enter_context(ThreadPoolExecutor(4,thread_name_prefix="warm-ocr"))
            pending = [warm.submit(read_crop,blank,None,reader) for reader in readers]
            return _annotate(track,frames,boxes_by_frame,fps,max_crops,readers[0],log,prepared,
                             primed=(readers,pending))
    with native_session(native) as engine:
        return _annotate(track,frames,boxes_by_frame,fps,max_crops,engine,log,prepared)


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


def _number_panel(torso, height):
    """Locate adjacent glyphs or a connected number on a visible torso.

    The detection box also includes the helmet, legs and raised arms. Rank
    glyphs by size and centrality before spending an OCR pass on the crop.
    """
    import cv2
    import numpy as np
    rows, width = torso.shape[:2]
    b,g,r = cv2.split(torso)
    gray = cv2.cvtColor(torso,cv2.COLOR_BGR2GRAY)
    # Bright numerals on dark cloth and coloured numerals on white cloth.
    colour = cv2.subtract(r,g)
    best = None
    light = (gray>132)&(cv2.absdiff(r,g)<52)
    channels = [((colour>44)&(cv2.subtract(r,b)>23)&(r>100), colour, False),
                (light, gray, False)]
    # Dark blue, green and black ink can have almost no red contrast. Only
    # search for negative contrast when the crop includes enough light fabric.
    if np.count_nonzero(light) > .18 * gray.size:
        channels.append((gray<100, cv2.bitwise_not(gray), True))
    for ink,channel,fallback in channels:
        if fallback and best is not None:
            break
        _,_,stats,_ = cv2.connectedComponentsWithStats(ink.astype(np.uint8))
        marks = [(x,y,w,h,n) for x,y,w,h,n in stats[1:].tolist()
                 if .09*height<=h<=.29*height and .2*h<=w<1.85*h and n>.19*h*w
                 and .11*height<y+.5*h<.45*height and 0<x<x+w<width and 0<y<y+h<rows]
        for left in marks:
            x,y,w,h,n = left
            for right in marks:
                u,v,a,bh,m = right
                if left!=right and not (x<u and -.20*h<u-x-w<.44*h and abs(v-y)<.33*h and abs(h-bh)<.38*h):
                    continue
                span = u+a-x
                center = abs(x+.5*span-.5*width)/width
                if not (.72*h<span<1.92*h and center<.25):
                    continue
                quality = (1-center)*min(1,n/(.48*h*w))*min(1,m/(.48*bh*a))*min(h,bh)
                if best is None or quality>best[0]:
                    best = quality, channel[max(min(y,v)-4,0):max(y+h,v+bh)+4,max(x-5,0):u+a+5]
    return best


def _turned_panel(torso, height):
    """Deskew a connected numeral panel, including the shadow side of a back."""
    import cv2
    import numpy as np

    _, green, red = cv2.split(torso)
    width = torso.shape[1]
    best = None
    for channel, cut in ((cv2.subtract(red, green), 40), (cv2.min(red, green), 90)):
        _, labels, stats, _ = cv2.connectedComponentsWithStats((channel > cut).astype(np.uint8))
        for index, (x,y,w,h,n) in enumerate(stats[1:].tolist(), 1):
            offset = abs(x+.5*w-.5*width) / width
            if (x<=1 or x+w>=width-1 or y<=0 or y+h>=len(torso)-1 or
                    not (.09*height<h<.265*height and .4*h<w<1.9*h and
                         .28<n/(w*h)<.84 and offset<.27 and .085*height<y+.5*h<.4*height)):
                continue
            mask = (labels[y:y+h,x:x+w] == index).astype(np.uint8)
            (cx,cy),(rw,rh),angle = cv2.minAreaRect(cv2.findNonZero(mask))
            # OpenCV versions differ in the sign convention for minAreaRect.
            if abs(angle)>45:
                angle += 90 if angle<0 else -90
                rw,rh = rh,rw
            if not (.42*rh<rw<1.95*rh and .08*height<rh<.275*height and abs(angle)<36):
                continue
            quality = (1-offset)*min(1,rw/rh+.22)*rh
            if quality<14 or (best and quality<=best[0]):
                continue
            matrix = cv2.getRotationMatrix2D((cx+x,cy+y), angle, 1.)
            matrix[:,2] += [rw/2+3-cx-x,rh/2+3-cy-y]
            ch = cv2.warpAffine(channel, matrix, (round(rw)+7,round(rh)+7), flags=cv2.INTER_CUBIC)
            best = quality,ch
    if not best:
        return None
    quality,ch = best
    core = ch[3:-3,3:-3]
    rim = np.concatenate((ch[0],ch[-1],ch[:,0],ch[:,-1]))
    quality *= min(1,core.std()/38)*min(1,(core.mean()-rim.mean())/45)
    return (quality,ch) if quality>=14 else None


def _even_light(channel, width=120, shadow="global"):
    """Even out shoulder shadows without removing a digit's internal gaps."""
    import cv2
    import numpy as np
    image = cv2.resize(channel,(width,100),interpolation=cv2.INTER_CUBIC)
    low,high = np.percentile(image,(12,92))
    cloth,ink = np.percentile(image,(12,92),axis=0)
    if shadow=="global":
        cloth.fill(low)
    elif shadow=="dark":
        cloth = np.maximum(cloth,low)
    else:
        cloth = np.minimum(cloth,low+22)
    cloth = cv2.GaussianBlur(cloth[None,:],(17,1),0)
    ink = cv2.GaussianBlur(ink[None,:],(17,1),0)
    normalized = np.clip((image-cloth)*255/np.maximum(max(1,(high-low)*.3),ink-cloth),0,255).astype(np.uint8)
    normalized[:6]=normalized[-6:]=0
    normalized[:,:6]=normalized[:,-6:]=0
    tile = np.full((200,242),255,np.uint8)
    tile[50:150,121-width//2:121-width//2+width] = 255-normalized
    return cv2.cvtColor(tile,cv2.COLOR_GRAY2BGR)


def _panel_crop(channel):
    """Normalize contrast and give isolated digits a quiet margin."""
    import cv2
    import numpy as np
    scaled = cv2.resize(channel,(132,120),interpolation=cv2.INTER_CUBIC)
    lo,hi = np.percentile(scaled,(20,94))
    ink = np.clip((scaled-lo)*255/max(50,hi-lo),0,255).astype(np.uint8)
    # Clear the outer margin so detached nameplate fragments do not touch
    # the number. Leave the interior contours and gaps between digits intact.
    tile = 255-cv2.resize(ink,(152,120))
    tile[:11]=tile[-10:]=255
    tile[:,:11]=tile[:,-10:]=255
    tile = cv2.copyMakeBorder(tile,40,40,45,45,cv2.BORDER_CONSTANT,value=255)
    return cv2.cvtColor(tile,cv2.COLOR_GRAY2BGR)


def _leaning_back(torso, height):
    """Recover saturated numbers on light fabric when the back is nearly horizontal."""
    import cv2
    import numpy as np

    _,g,r = cv2.split(torso)
    red = cv2.subtract(r,g)
    if cv2.minMaxLoc(red)[1]<95:
        return None
    width = torso.shape[1]
    _,labels,stats,_ = cv2.connectedComponentsWithStats((red>54).astype(np.uint8))
    best = None
    for index,(x,y,w,h,n) in enumerate(stats[1:].tolist(),1):
        if (x<=2 or y<=1 or x+w>=width-2 or y+h>=len(torso)-1 or
                not (.095*height<h<.245*height and .73*h<w<1.98*h and .14<n/(w*h)<.72
                     and .115*height<y+.5*h<.38*height and abs(x+.5*w-.5*width)<.26*width)):
            continue
        ink = (labels[y:y+h,x:x+w]==index).astype(np.uint8)
        points = cv2.findNonZero(ink).reshape(-1,2).astype(np.float32)
        _,axes,energy = cv2.PCACompute2(points,mean=None)
        theta = np.rad2deg(np.arctan2(axes[0,1],axes[0,0]))
        # The principal axis follows the strokes on a foreshortened back.
        # Thin stripes and broad, upright numbers use the regular paths.
        ratio = energy[0,0]/max(.01,energy[1,0])
        if not (18<abs(theta)<70 and 1.5<ratio<9):
            continue
        angle = -65 if theta>0 else 65
        matrix = cv2.getRotationMatrix2D((0,0),angle,1.)
        projected = points@matrix[:,:2].T
        corner = projected.min(axis=0)
        rw,rh = projected.max(axis=0)-corner
        if not (.48*rh<rw<2.1*rh):
            continue
        matrix[:,2] = 5-corner-matrix[:,:2]@[x,y]
        # Retain a faint adjacent digit, including ink below the segmentation
        # threshold. Use green darkness to suppress warm white highlights.
        channel = cv2.min(255-g,cv2.add(red,red))
        crop = cv2.warpAffine(channel,matrix,(round(rw)+15,round(rh)+11),flags=cv2.INTER_CUBIC)
        if not best or n>best[0]:
            best = n,crop
    return best


def _nearby_torsos(pid, seeds, allowed, boxes, frames, fps):
    """Read original pixels between adjacent detections, never synthesize pixels."""
    if not isinstance(frames,dict):
        return
    ticks = sorted(allowed)
    pairs = [(a,b) for a,b in zip(ticks,ticks[1:])
             if 1<b-a<=min(6,max(3,round(.14*fps))) and (a in seeds or b in seeds)]
    for a,b in pairs:
        left = boxes.get(a,boxes.get(str(a),{})).get(pid)
        right = boxes.get(b,boxes.get(str(b),{})).get(pid)
        if left is None or right is None:
            continue
        height = min(left[3]-left[1],right[3]-right[1])
        if max(abs(u-v) for u,v in zip(left,right))>.40*height:
            continue
        for f in range(a+1,b):
            if f not in frames:
                continue
            x,y,r,bottom = (int(u+(v-u)*(f-a)/(b-a)) for u,v in zip(left,right))
            h = bottom-y
            torso = frames[f][y+int(.04*h):y+int(.56*h),x:r]
            if torso.size:
                yield f,torso,h


def _adjacent_ink(seed, box, frames, ticks, bands, fps):
    """Follow a high-contrast torso across unsampled exposures only.

    A missing or rejected detector box is never an OCR vote. Stop at the
    first cut, ambiguous match, overlay or existing detector tick.
    """
    import cv2
    if not isinstance(frames, dict) or seed not in frames or fps < 14:
        return
    x,y,r,b = map(int,box)
    h = b-y
    top,end = y+int(.04*h), y+int(.56*h)
    patch = frames[seed][top:end,x:r]
    margin = round(.18*h)
    if patch.size == 0 or cv2.meanStdDev(patch)[1].max() < 25:
        return
    for sign in (-1,1):
        for gap in range(1, min(2,round(.08*fps))+1):
            f = seed + sign*gap
            if f in ticks or f not in frames:
                break
            image = frames[f]
            rows,cols = image.shape[:2]
            if x < margin or r+margin > cols or top < margin or end+margin > rows:
                break
            roi = image[top-margin:end+margin,x-margin:r+margin]
            scores = cv2.matchTemplate(roi,patch,cv2.TM_CCOEFF_NORMED)
            _,peak,_,(u,v) = cv2.minMaxLoc(scores)
            if peak < .70 or max(abs(u-margin),abs(v-margin)) > .10*h:
                break
            pad = max(2,round(.055*h))
            scores[max(0,v-pad):v+pad+1,max(0,u-pad):u+pad+1] = -1
            if cv2.minMaxLoc(scores)[1] > peak-.06:
                break
            a = top+v-margin
            if bands[int(90*a/rows):int(90*(a+end-top)/rows)+1].any():
                break
            torso = roi[v:v+end-top,u:u+r-x]
            panel = _number_panel(torso,h)
            if panel is None:
                break
            yield f,panel[1]


def _extra_panels(pid, candidates, views, boxes, frames, fps, engine, executable, readings, bands):
    """Use a small number of untouched neighboring exposures after a seed read."""
    allowed = [entry[1] for entry in candidates]
    def probe(f, channel):
        try:
            hits = read_crop(_panel_crop(channel)[:,:,0],executable,engine)
        except (OSError,subprocess.TimeoutExpired,ValueError):
            return
        readings.extend({**hit,"frame":f} for hit in hits if int(hit["number"])>=10)

    # Preserve the orientation of a successful upright read. A turned crop
    # may clip one of two digits on the neighboring frame. A second crop of
    # the same exposure never counts as an independent observation.
    upright = (sys.platform=="win32" and bool(readings)
               and any(row[-2] is not None and row[1] in {r["frame"] for r in readings}
                       for row in candidates))
    if sys.platform=="win32" and not readings:
        # WinRT already retries several contrast transforms internally.
        # A quiet margin on raw rectified ink preserves thin strokes.
        turned = sorted(((entry[-1][0],entry[1],entry[-1][1]) for entry in candidates if entry[-1]),
                        reverse=True)
        for _,f,ch in turned[:2]:
            if min(ch.shape)>=28:
                probe(f,ch)
            if readings:
                break
    leaning = False
    if not readings:
        tilted = []
        for f in allowed:
            if f not in views:
                continue
            _,torso,h = views[f]
            panel = _leaning_back(torso,h)
            if panel:
                tilted.append((panel[0],f,panel[1]))
        if len(tilted)<2:
            return
        leaning = True
        for _,f,ch in sorted(tilted,reverse=True)[:2]:
            probe(f,ch)
            if readings:
                break
    if not readings or any(hit["number"]<10 for hit in readings):
        return
    seeds = {hit["frame"] for hit in readings}
    if (upright and len(seeds)==1 and
            all(hit.get("source")=="enclosed block digits" for hit in readings)):
        seed = next(iter(seeds))
        box = boxes.get(seed,{}).get(pid)
        if box is not None:
            for f,channel in _adjacent_ink(seed,box,frames,boxes,bands,fps):
                probe(f,channel)
            return
    for index,(f,torso,h) in enumerate(_nearby_torsos(pid,seeds,allowed,boxes,frames,fps)):
        if index>=6:
            break
        panel = _number_panel(torso,h) if upright else None
        if panel is None:
            panel = _leaning_back(torso,h) if leaning else _turned_panel(torso,h)
        if panel:
            probe(f,panel[1])
            if consensus(readings) or len(readings)>=6:
                return


def _panels(image, rect):
    x1,y1,x2,y2 = rect
    height = int(y2)-int(y1)
    top = int(y1)+int(.04*height)
    bottom = int(y1)+int(.56*height)
    torso = image[top:bottom,int(x1):int(x2)]
    return top, _number_panel(torso, height), _turned_panel(torso, height)


def prepare_panels(image, bodies):
    """Overlap crop geometry with camera calibration. Never run OCR or vote here."""
    height,width = image.shape[:2]
    candidates = {}
    # Limit speculative work on crowded sidelines. Unprepared boxes take
    # the same path once identity and field filtering finish.
    for rect, detection in sorted(bodies.items(), key=lambda row: -row[1].score):
        if len(candidates) >= 24 or detection.score <= .5:
            break
        x1,y1,x2,y2 = rect
        if y2-y1<65 or x2-x1<25 or x1<0 or y1<0 or x2>=width or y2>=height:
            continue
        top, panel, turned = _panels(image, rect)
        # The straight crop may be a view of a larger channel.
        if panel:
            panel = (panel[0], panel[1].copy())
        candidates[rect] = top, panel, turned
    return candidates


def _annotate(track,frames,boxes_by_frame,fps,max_crops,native,log,prepared=None,*,primed=None):
    import cv2
    import numpy as np
    executable=shutil.which("tesseract")
    if not executable and not native:
        track.meta["jerseys"]={"available":False,"reason":"optional tesseract executable unavailable"}
        return {}
    candidates=defaultdict(list)
    single_views=defaultdict(dict)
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
        panels = prepared.get(frame, {}).get("panels", {}) if prepared else {}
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
            panel=turned=None
            if native:
                rect = (x1,y1,x2,y2)
                top,panel,turned = panels[rect] if rect in panels else _panels(image,rect)
                # Keep only isolated torso pixels, never the whole frame.
                # Bound the fallback cost for long clips and sideline shots.
                if h>=115 and w>=45 and w*h<=110000 and len(single_views[pid])<100:
                    body_height=int(y2)-int(y1)
                    bottom=int(y1)+int(.56*body_height)
                    single_views[pid][frame]=(frame,image[top:bottom,int(x1):int(x2)].copy(),body_height)
                if panel or turned or frame in single_views[pid]:
                    ya=top
            candidates[pid].append((sharp*np.sqrt(w*h),frame,crop.copy(),tight.copy(),ya/height,yb/height,panel,turned))
    bands = _overlay_rows(samples)
    blocked = 0
    for pid, entries in candidates.items():
        keep = [(score, f, crop, tight,panel,turned) for score,f,crop,tight,a,b,panel,turned in entries
                if not bands[int(a*90):int(b*90)+1].any()]
        blocked += len(entries)-len(keep)
        candidates[pid] = keep
    candidates = {pid: entries for pid, entries in candidates.items() if entries}
    observations={};accepted={}
    def read_player(choices, engine):
        # Prioritize promising chest panels across distinct source frames.
        # Nearby frames can reveal a digit briefly as the player turns.
        panels=sorted(((panel[0],f,panel[1]) for _,f,_,_,panel,_ in choices if panel),reverse=True)
        turned=sorted(((t[0],f,t[1]) for _,f,_,_,_,t in choices if t),reverse=True)
        choices=[row[:4] for row in choices]
        selected=[]
        result=[]
        for quality,frame,channel in panels:
            # Give large, high-contrast marks a few more attempts. Lower
            # quality tracks still get the full budget once any digit is read.
            if not result and len(selected)>=(4 if quality>=28 else 1):
                break
            if quality<12 or len(selected)>=max_crops-2:
                break
            if any(abs(frame-f)<fps*.095 for f in selected):
                continue
            selected.append(frame)
            try:
                readings=read_crop(_panel_crop(channel)[:,:,0],executable,engine)
            except (OSError,subprocess.TimeoutExpired,ValueError):
                continue
            result.extend({**r,"frame":frame} for r in readings)
            if consensus(result):
                break
        if engine and consensus(result):
            return result
        if engine and len(turned)>=3 and len({r["frame"] for r in result})<2:
            # Probe the clearest backs first, then spend extra views only
            # after a seed read. A new aspect is never a new source frame.
            for width,shadow in ((120,"global"),(100,"soft"),(120,"dark"),(140,"soft")):
                for index,(_,frame,channel) in enumerate(turned[:max_crops]):
                    if index>=2 and not result:
                        break
                    if any(frame==r["frame"] for r in result):
                        continue
                    try:
                        readings=read_crop(_even_light(channel,width,shadow)[:,:,0],executable,engine)
                    except (OSError,subprocess.TimeoutExpired,ValueError):
                        continue
                    result.extend({**r,"frame":frame} for r in readings)
                    if consensus(result):
                        return result
                if not result:
                    break
        if engine and not result and selected:
            return []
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
        for _,frame,crop,tight in diverse+remaining:
            if panels and engine and len({r["frame"] for r in result})>=2 and len({r["number"] for r in result})==1:
                break
            if any(abs(frame-f)<fps*.24 for f in selected):
                continue
            selected.append(frame)
            try:
                readings=read_crop(crop,executable,engine)
            except (OSError,subprocess.TimeoutExpired,ValueError):
                readings=[]
            result.extend({**r,"frame":frame} for r in readings)
            if len(selected)>=max_crops or (engine and not result and len(selected)>=3):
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
                panels_by_frame=dict((f,ch) for _,f,ch in panels)
                extra=0
                for _,frame,crop,tight in sorted(remaining, key=lambda v:min(abs(v[1]-f) for f in seen)):
                    if min(abs(frame-f) for f in seen) > fps*.65 or any(abs(frame-f)<fps*.095 for f in selected):
                        continue
                    selected.append(frame)
                    try:
                        image = _panel_crop(panels_by_frame[frame]) if frame in panels_by_frame else crop
                        readings=read_crop(image,executable,engine)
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

    def recognize(pid, engine):
        readings = read_player(candidates[pid], engine)
        views = single_views.get(pid)
        # Even one native read vetoes shape-only fallback. Run this while
        # other workers wait on OCR pipes, without a later serial pass.
        if not readings and views and len(views)>=4:
            from .single_numbers import observations as shape_reads
            allowed = (entry[1] for entry in candidates[pid])
            readings.extend(shape_reads(views[f] for f in allowed if f in views))
        if engine and views and not consensus(readings):
            _extra_panels(pid,candidates[pid],views,boxes_by_frame,frames,fps,engine,executable,readings,bands)
        return readings

    # A helper owns its pipes for its lifetime. Take the next unclaimed
    # player after each complete read, keeping all votes for one player
    # together. Start the longest tracks first and restore roster order.
    if primed:
        for task in primed[1]:
            try:
                task.result()
            except (OSError,subprocess.TimeoutExpired,ValueError):
                pass
    if isinstance(native,_VisionSession) and len(candidates) >= 6 and os.environ.get("HINDSIGHT_SERIAL_TRACKING") != "1":
        from collections import deque
        from concurrent.futures import ThreadPoolExecutor
        pending = deque(sorted(candidates, key=lambda pid: -len(candidates[pid])))
        workers = min(4, (len(pending)+2)//3, max(2,(os.cpu_count() or 4)//2))
        def drain(binary):
            results = {}
            with native_session(binary) as engine:
                while True:
                    try:
                        pid = pending.popleft()
                    except IndexError:
                        return results
                    results[pid] = recognize(pid, engine)
        with ThreadPoolExecutor(max_workers=workers-1, thread_name_prefix="hindsight-jersey") as pool:
            tasks = [pool.submit(drain,primed[0][i+1] if primed else native.binary) for i in range(workers-1)]
            seen = drain(native)
            for task in tasks:
                seen.update(task.result())
        observations = {pid:seen[pid] for pid in candidates}
    else:
        observations = {pid:recognize(pid, native) for pid in candidates}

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
    method = ("Windows OCR" if sys.platform=="win32" else "Apple Vision") if native else "Tesseract"
    if any(r.get("source")=="isolated block digit" for rows in observations.values() for r in rows):
        method += " + isolated block digit matching"
    track.meta["jerseys"]={"available":True,"method":method+"; agreement across at least three independent frames",
        "accepted":accepted,"observations":observations,"overlayCropsSkipped":blocked,"note":"OCR estimates; conflicting or unreadable jerseys remain unknown."}
    log(f"    jerseys: {len(accepted)}/{len(track.roster)} agreed across multiple frames")
    return accepted
