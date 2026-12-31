"""Short, image-only person tracks for film without reliable field calibration.

Track IDs are scoped to this camera shot. No team, roster, ball, ground point
or identity across separate tracklets is inferred from screen position.
"""
from __future__ import annotations

import numpy as np


def _candidate(image, detection):
    import cv2

    h, w = image.shape[:2]
    d = detection
    if d.kind != "body" or d.score < .5 or d.height < h * .095 or d.width < w * .015:
        return None
    rect = np.clip(np.array([d.x1 / w, d.y1 / h, d.x2 / w, d.y2 / h]), 0, 1)
    x, y, right, bottom = rect
    if bottom < .58 or right <= x or bottom <= y:
        return None
    # A small central torso patch reduces the amount of background seen as
    # the camera follows a person. Keep dark and light jerseys distinguishable.
    l, t, r, b = np.rint((.78*rect + .22*rect[[2,3,0,1]]) * [w,h,w,h]).astype(int)
    crop = image[t:(t+b)//2, l:r]
    if not crop.size:
        return None
    patch = cv2.resize(crop, (20, 20), interpolation=cv2.INTER_AREA)
    hist = cv2.calcHist([patch], [0,1,2], None, [5,5,5], [0,256]*3)
    return rect, np.sqrt(hist.reshape(-1) / 400), float(d.score)


def film_tracks(frames, boxes, fps):
    """Link consecutive detections by mutual, unambiguous matches only."""
    def iou(a, b):
        extent = np.maximum(0., np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2]))
        shared = extent[0]*extent[1]
        return shared / max(1e-9, (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - shared)

    chains = []
    previous = []
    last_frame = None
    for frame in sorted(boxes):
        if last_frame is None or frame - last_frame > max(1, .16*fps):
            previous = []
        last_frame = frame
        image = frames[frame]
        found = []
        for d in sorted(boxes[frame], key=lambda box: -box.score):
            detection = _candidate(image, d)
            if detection is None or any(iou(detection[0], v[0]) > .55 for v in found):
                continue
            found.append(detection)
            if len(found) == 24:
                break
        scores = np.zeros((len(previous)+1, len(found)+1))
        for i, (prior, color, _) in enumerate(previous):
            for j, (box, patch, _) in enumerate(found):
                overlap = iou(prior, box)
                appearance = float(patch @ color)
                if overlap > .24 and appearance > .52:
                    scores[i,j] = .7*overlap + .3*appearance
        following = []
        for j, (box, patch, score) in enumerate(found):
            i = int(scores[:,j].argmax())
            best = scores[i,j]
            if (best >= .48 and best - np.max(np.delete(scores[:,j], i)) >= .085
                    and best - np.max(np.delete(scores[i], j)) >= .085):
                chain = previous[i][2]
            else:
                chain = []
                chains.append(chain)
            chain.append(dict(frame=int(frame), box=np.round(box, 5).tolist(), score=round(score, 3)))
            following.append((box, patch, chain))
        previous = following

    def prominence(chain):
        return sum((p["box"][3] - p["box"][1])*p["score"] for p in chain)

    stable = [c for c in chains if len(c) >= 4 and c[-1]["frame"]-c[0]["frame"] >= .28*fps]
    return dict(mode="image", fps=float(fps), startFrame=int(min(frames)), stopFrame=int(max(frames)+1),
                tracks=[dict(samples=c) for c in sorted(stable, key=prominence, reverse=True)[:24]])
