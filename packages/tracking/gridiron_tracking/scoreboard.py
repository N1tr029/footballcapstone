"""Read a broadcast graphic locally. Each vote belongs to one source frame.

The scoreboard is independent of the painted-line detector. Never use a
distance inferred from a camera fit as evidence for text on the scoreboard.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import math
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import jerseys

_DOWN = re.compile(r"\b(1ST|2ND|3RD|4TH|[1-4])\s*(?:&|AND)\s*(GOAL|G|[1-9I][0-9O]?)\b")
_QUARTER = re.compile(r"(?:Q([1-4])|([1-4])(?:ST|ND|RD|TH)(?: QTR)?|OT)")
_TIME = re.compile(r"(\d{0,2}):([0-5]\d)")


def _captions(strip, session, tesseract):
    import cv2

    ok, encoded = cv2.imencode(".jpg", strip, [cv2.IMWRITE_JPEG_QUALITY, 96])
    if not ok:
        return []
    if session:
        payload = {"png": base64.b64encode(encoded).decode(), "scoreboard": True}
        return json.loads(session.read(json.dumps(payload).encode()))
    result = subprocess.run([tesseract, "stdin", "stdout", "--psm", "11", "tsv"],
                            input=encoded.tobytes(), capture_output=True, timeout=3)
    h, w = strip.shape[:2]
    return [dict(text=r["text"], confidence=float(r["conf"])/100, x=int(r["left"])/w,
                 y=int(r["top"])/h, width=int(r["width"])/w, height=int(r["height"])/h)
            for r in csv.DictReader(io.StringIO(result.stdout.decode(errors="ignore")), delimiter="\t")
            if r.get("text", "").strip()]


def _row_scores(strip, words, clock, quarter, down):
    """Horizontal score strip with two equal team panels and a possession bar.

    Accept a margin only when both large score digits and exactly one yellow
    marker are present. A timeout pip or the play clock is not possession.
    """
    import cv2
    import numpy as np

    # This layout places the quarter directly left of the game clock.
    cx, cy = clock[1:3]
    if not (.61 < cx < .66 and .035 < cx-quarter[1] < .075
            and .10 < down[1]-cx < .17 and abs(down[2]-cy) < .05):
        return None
    h, w = strip.shape[:2]
    scores, possession = [], []
    for col in (.336, .530):
        def tile(left, right, top, bottom):
            return strip[max(0, round(h*(cy+top))):round(h*(cy+bottom)),
                         round(w*(col+left)):round(w*(col+right))]
        bar = tile(-.019, .019, -.145, -.078)
        if not bar.size:
            return None
        yellow = cv2.inRange(cv2.cvtColor(bar, cv2.COLOR_BGR2HSV), (17, 75, 145), (38, 255, 255))
        possession.append((yellow > 0).mean(axis=1).max() > .75)
        found = [int(t) for t, x, y, height in words if abs(x-col) < .014 and abs(y-cy) < .04
                 and height > .12 and re.fullmatch(r"\d{1,2}", t)]
        if len(found) == 1:
            scores.append(found[0])
            continue
        # Vision frequently suppresses a standalone zero. Require one large
        # upright white ring with a single centred opening in the score cell.
        cell = tile(-.018, .018, -.09, .095)
        if not cell.size:
            return None
        mask = cv2.inRange(cell, (158, 158, 158), (255, 255, 255))
        contours, tree = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if len(contours) != 2:
            return None
        outer, inner = sorted(contours, key=cv2.contourArea, reverse=True)
        x, y, a, b = cv2.boundingRect(outer)
        i, j, u, v = cv2.boundingRect(inner)
        if not (tree[0, 1, 3] == 0 and .64 < a/b < .95 and b > .55*len(cell)
                and .25 < u/a < .66 and .45 < v/b < .85 and abs(2*(i-x)+u-a) < .21*a):
            return None
        scores.append(0)
    if sum(possession) != 1:
        return None
    return scores if possession[0] else scores[::-1]


def parse(captions, strip=None):
    """Extract one graphic. Coordinates are fractions of the OCR band."""
    words = [(str(c["text"]).upper().strip(), c["x"]+c["width"]/2, c["y"]+c["height"]/2, c["height"])
             for c in captions if c.get("text") and .4 <= c.get("confidence", 0) <= 1]
    readings = []
    for word in words:
        text, x, y, height = word
        # Some OCR engines split a caption into "3rd", "&" and "6".
        joined = " ".join(t for t, xx, yy, _ in sorted(words, key=lambda r:r[1])
                          if x <= xx < x+.125 and abs(yy-y) < .055)
        down = _DOWN.match(joined)
        if down:
            # OCR sometimes returns capital I and O for upright digits. Limit
            # repairs to the distance cell after an explicit down separator.
            dist = down.group(2).replace("I", "1").replace("O", "0")
            readings.append(((int(down[1][0]), "Goal" if dist.startswith("G") else dist), word))
    if len({value for value, _ in readings}) != 1:
        return {}
    (dn, distance), anchor = min(readings, key=lambda r:r[1][3])
    result = dict(down=dn, distance=distance)
    pairs = []
    for clock in words:
        match = _TIME.fullmatch(clock[0])
        if not match:
            continue
        seconds = int(match[1] or 0)*60+int(match[2])
        if seconds > 900:
            continue
        for q in words:
            period = _QUARTER.fullmatch(q[0])
            if not period or q == anchor or abs(q[1]-clock[1]) > .14 or abs(q[2]-clock[2]) > .26:
                continue
            pairs.append((period[1] or period[2] or "OT", seconds, clock, q))
    if len(pairs) != 1:
        return result
    period, seconds, clock, q = pairs[0]
    result.update(period=period, seconds=seconds)
    scores = None
    if abs(q[1]-clock[1]) < .035 and .07 < q[2]-clock[2] < .25 and clock[2]-anchor[2] > .12:
        # A stacked clock between two scores, with the down banner attached
        # above the score of the team in possession.
        left, right = [], []
        for text, x, y, height in words:
            if (.036 < abs(x-clock[1]) < .119 and abs(y-clock[2]) < .15 and height > 1.45*clock[3]
                    and re.fullmatch(r"\d{1,2}", text)):
                (left if x < clock[1] else right).append(int(text))
        if len(left) == len(right) == 1 and .04 < abs(anchor[1]-clock[1]) < .21:
            scores = (left[0], right[0]) if anchor[1] < clock[1] else (right[0], left[0])
    elif strip is not None:
        scores = _row_scores(strip, words, clock, q, anchor)
    if scores is not None:
        result.update(offenseScore=scores[0], defenseScore=scores[1], margin=scores[0]-scores[1])
    return result


def consensus(readings, fps):
    """Conflicting downs indicate a cut or a changing graphic. Abstain."""
    rows = sorted((i, r) for i, r in readings.items() if r.get("down"))
    if len(rows) < 2 or len({(r["down"], r["distance"]) for _, r in rows}) != 1:
        return {}
    first = rows[0][1]
    result = dict(down=first["down"], distance=first["distance"], frames=[i for i, _ in rows])
    for key in ("period", "margin"):
        values = [r[key] for _, r in rows if key in r]
        if len(values) >= 2 and len(set(values)) == 1:
            result[key] = values[0]
    result["hasMargin"] = "margin" in result
    # Different scorelines can have the same margin. Vote on complete pairs
    # and retain the independently confirmed margin for older recordings.
    pairs = [(r["offenseScore"], r["defenseScore"]) for _, r in rows
             if "offenseScore" in r and "defenseScore" in r]
    if len(pairs) >= 2 and len(set(pairs)) == 1 and pairs[0][0]-pairs[0][1] == result.get("margin"):
        result.update(hasScores=True, offenseScore=pairs[0][0], defenseScore=pairs[0][1])
    clocks = [(i, r["seconds"]) for i, r in rows if "seconds" in r]
    if ("period" in result and len(clocks) >= 2 and all(
            0 <= a-b <= math.ceil((j-i)/fps) for (i, a), (j, b) in zip(clocks, clocks[1:]))):
        i, seconds = clocks[-1]
        result.update(clock=f"{seconds//60}:{seconds%60:02d}", clockFrame=i)
    return result


def sample_indices(frames, fps, snap=None):
    """Select the same few pre-snap samples for background and inline reads."""
    if not frames or not fps or fps <= 0:
        return []
    keys = sorted(frames)
    end = snap if snap is not None else keys[0]+.9*fps
    targets = [end-fps*s for s in (.7, .35, 0)]
    return sorted({min(keys, key=lambda f:abs(f-target)) for target in targets})


def read(frames, fps, snap=None, log=lambda _: None, *, sampled=False):
    """Bounded local read. No video, text or frame leaves the device."""
    import cv2

    # The background worker receives the selected frames only. Estimating
    # another snap relative to this shorter window would drop its first read.
    indices = sorted(frames) if sampled else sample_indices(frames, fps, snap)
    if len(indices) < 2:
        return {}
    try:
        native = jerseys.native_binary(Path(tempfile.gettempdir())/"hindsight-scoreboard")
        tess = None if native else shutil.which("tesseract")
        if not native and not tess:
            return {}
        with jerseys.native_session(native) as session:
            for low, high in ((.75, .97), (.015, .235)):
                readings = {}
                for i in indices:
                    frame = frames[i]
                    band = frame[round(low*len(frame)):round(high*len(frame))]
                    strip = cv2.resize(band, (1800, 223))
                    readings[i] = parse(_captions(strip, session, tess), strip)
                    if len(readings) == 2 and not any(readings.values()):
                        break
                result = consensus(readings, fps)
                if result:
                    return result
    except (OSError, ValueError, TypeError, subprocess.SubprocessError, cv2.error) as exc:
        log(f"    scoreboard unavailable: {exc}")
    return {}


def at_frame(path, frame, start=0, stop=None):
    """Read a previous upload without rerunning identities or decoding a whole game."""
    from .video import VideoSource, VideoFrames

    with VideoSource(path) as src:
        fps = src.info.fps
        stop = min(stop or src.info.n_frames, src.info.n_frames)
        if not fps or not (0 <= start <= frame < stop):
            return {}
        first = max(start, frame-round(.7*fps))
        end = min(stop, max(frame+1, first+round(.7*fps)+1))
        return read(VideoFrames(src, first, end), fps, end-1)
