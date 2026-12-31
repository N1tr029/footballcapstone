"""Conservative airborne football sightings from colour and temporal motion.

Brown pixels alone are not evidence: skin, helmets and broadcast graphics share
that colour. Candidates must be isolated over turf, outside person boxes, and
form a sustained moving trajectory after camera compensation. Missing hands and
occlusions are deliberately left unknown. A dark ball blurred into green turf can
lose its hue. Check that separately against the preceding camera-aligned image.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment


@dataclass
class Sighting:
    frame: int
    pixel: tuple[float, float]
    field: tuple[float, float]
    bbox: tuple[int, int, int, int]
    confidence: float

    def to_json(self):
        return asdict(self)


def candidates(image, boxes, homography, frame):
    import cv2

    height, width = image.shape[:2]
    scale = width / 1920
    pad = max(3, round(8 * scale))
    top, bottom = int(height * .1), int(height * .77)
    if top >= bottom:
        return []
    # Preserve the turf ring at both crop edges. All returned coordinates
    # are in the original source image, including the component centroids.
    origin = max(0, top - pad)
    hsv = cv2.cvtColor(image[origin:bottom + pad], cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv[top-origin:bottom-origin], (0, 55, 25), (24, 255, 200))
    for x1, y1, x2, y2 in boxes:
        cv2.rectangle(mask, (max(0, int(x1) - 3), int(y1) - 3 - top),
                      (int(x2) + 3, int(y2) + 3 - top), 0, -1)
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    out = []
    _, _, widths, heights, areas = stats[1:].T
    # Thin brown compression fringes along diagonal stripes can have the
    # same bounding box and apparent motion as a football during a pan.
    # Require a filled component and a solid core around its centroid.
    possible = ((areas >= .40 * widths * heights)
                & (areas >= 20 * scale ** 2) & (areas <= 650 * scale ** 2)
                & (2 * widths >= heights) & (widths <= 3 * heights)
                & (heights >= 5 * scale) & (widths >= 6 * scale))
    for index in np.flatnonzero(possible) + 1:
        x, y, w, h, _ = stats[index]
        cx, cy = np.rint(centers[index]).astype(int)
        radius = max(1, min(3, round(.2 * min(w, h))))
        core = mask[max(0, cy-radius):cy+radius+1, max(0, cx-radius):cx+radius+1]
        if 2 * np.count_nonzero(core) <= core.size:
            continue
        y += top
        pixel = centers[index] + [0, top]
        ring = hsv[max(0, y-origin-pad):y-origin+h+pad, max(0, x-pad):x+w+pad]
        turf = ((ring[:, :, 0] >= 25) & (ring[:, :, 0] <= 95) & (ring[:, :, 1] >= 40))
        if turf.mean() < .45:
            continue
        # This is a ground-plane projection of a visible airborne point. Camera
        # height inferred from a monocular broadcast homography is unstable during
        # a fast pan; applying a guessed 1-yard correction invents large jumps.
        xy = np.asarray(homography.to_field([pixel])).reshape(-1, 2)[0]
        if not (np.isfinite(xy).all() and 0 <= xy[0] <= 120 and 0 <= xy[1] <= 53.4):
            continue
        out.append(Sighting(frame, tuple(map(float, pixel)), tuple(map(float, xy)),
                            (int(x), int(y), int(x+w), int(y+h)), float(turf.mean())))
    return out


def max_frame_gap(fps):
    """Allow the same short interruption for 30 fps and 60 fps film."""
    return max(2, round(fps / 15))


def unique_sightings(flights, audit):
    """Keep flight boundaries and withhold any frame with competing tracks."""
    observations = {}
    disputed = set()
    for identity, flight in enumerate(flights):
        for point in flight:
            if point.frame in observations:
                disputed.add(point.frame)
            observations[point.frame] = dict(point.to_json(), flightId=identity)
    for frame in disputed:
        del observations[frame]
    audit["ambiguousFrames"] = sorted(disputed)
    return observations


def link(candidates_by_frame, fps, min_sightings=6, audit=None, *, min_span=3.):
    """Keep sustained flights, rejecting stationary stains and single-frame noise."""
    tracks = []
    active = []
    max_gap = max_frame_gap(fps)
    for frame, observations in sorted(candidates_by_frame.items()):
        remaining = []
        for history in active:
            if frame - history[-1].frame <= max_gap:
                remaining.append(history)
            elif len(history) >= min_sightings:
                tracks.append(history)
        active = remaining
        cost = np.full((len(active), len(observations)), 1e6)
        for i, history in enumerate(active):
            last = history[-1]
            dt = (frame - last.frame) / fps
            velocity = np.zeros(2)
            if len(history) >= 2:
                prev = history[-2]
                velocity = ((np.array(last.field) - prev.field)
                            / ((last.frame - prev.frame) / fps))
            predicted = np.array(last.field) + velocity * dt
            for j, point in enumerate(observations):
                displacement = np.linalg.norm(np.array(point.field) - last.field)
                residual = np.linalg.norm(np.array(point.field) - predicted)
                old_area = (last.bbox[2]-last.bbox[0]) * (last.bbox[3]-last.bbox[1])
                area = (point.bbox[2]-point.bbox[0]) * (point.bbox[3]-point.bbox[1])
                prediction_gate = 40 * dt + .35 if len(history) < 2 else max(.8, 25 * dt)
                if displacement <= 40 * dt + .35 and residual <= prediction_gate and .35 < area/old_area < 2.8:
                    cost[i, j] = residual
        used = set()
        for i, j in zip(*linear_sum_assignment(cost)):
            if cost[i, j] < 1e6:
                active[i].append(observations[j])
                used.add(j)
        active.extend([point] for j, point in enumerate(observations) if j not in used)
    tracks.extend(active)
    tracks.sort(key=lambda t: t[0].frame)
    flights = []
    revisions = []
    for history in tracks:
        if len(history) < min_sightings:
            continue
        from .ball import BallSample, reconcile
        checked = reconcile([p.frame/fps for p in history],
                            [BallSample(p.frame/fps, *p.field, "detected", p.confidence) for p in history],
                            max_speed=40., max_gap=max(.2, 3/fps), extrapolate=False)
        accepted = {round(s.t*fps) for s in checked.samples if s.source == "detected"}
        revisions.extend({**point, "sourceFrame": round(point["t"]*fps)}
                         for point in checked.consistency["rejectedObservations"])
        history = [p for p in history if p.frame in accepted]
        if len(history) < min_sightings:
            continue
        xy = np.array([p.field for p in history])
        span = np.linalg.norm(xy[-1] - xy[0])
        duration = (history[-1].frame - history[0].frame) / fps
        if span < min_span or not 10 <= span / duration <= 40:
            continue
        # A sustained direction is necessary; a stain jittering with registration
        # error cannot qualify by accumulating a long zig-zag distance.
        length = np.linalg.norm(np.diff(xy, axis=0), axis=1).sum()
        if span / max(length, 1e-6) < .85:
            continue
        flights.append(history)
    if audit is not None:
        audit.update(candidateSightings=sum(len(points) for points in candidates_by_frame.values()),
                     confirmedFlights=len(flights), rejectedObservations=revisions,
                     method="sustained motion with retrospective candidate consistency")
    return flights


def _moving(image, boxes, h, frame, previous):
    """Find compact dark objects newly covering turf, without relying on hue."""
    import cv2

    height, width = image.shape[:2]
    top = int(height * .1)
    ratio = width / 960
    rows = int(height*.67/ratio)
    if width < 320 or rows < 12 or rows > 1920:
        return None, []
    small = cv2.resize(image[top:int(height*.77)], (960, rows))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    view = np.array([[ratio, 0, 0], [0, ratio, top], [0, 0, 1.]])
    state = (frame, gray, h, view)
    if previous is None or frame != previous[0]+1:
        return state, []
    try:
        warp = np.linalg.inv(view) @ h.H @ previous[2].H_inv @ previous[3]
    except np.linalg.LinAlgError:
        return state, []
    background = cv2.warpPerspective(previous[1], warp, gray.shape[::-1])
    mask = cv2.inRange(cv2.subtract(background, gray), 18, 255) & cv2.inRange(gray, 8, 110)
    for x1, y1, x2, y2 in boxes:
        cv2.rectangle(mask, (int(x1/ratio), int((y1-top)/ratio)),
                      (int(x2/ratio), int((y2-top)/ratio)), 0, -1)
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    _, _, w, v, area = stats[1:].T
    usable = ((area >= .42*w*v) & (area >= 9) & (area <= 150)
              & (1.7*w >= v) & (w <= 2.35*v) & (v >= 4) & (w >= 4))
    found = []
    for i in np.flatnonzero(usable)+1:
        x, y, dx, dy, _ = stats[i]
        cx, cy = np.rint(centers[i]).astype(int)
        pad = max(4, round(.6*max(dx,dy)))
        if (x < pad or y < pad or x+dx+pad >= gray.shape[1] or y+dy+pad >= gray.shape[0]
                or mask[cy-1:cy+2,cx-1:cx+2].mean() < 90 or gray[y:y+dy,x:x+dx].min() > 97):
            continue
        b, g, r = cv2.split(small[y-pad:y+dy+pad,x-pad:x+dx+pad].astype(np.int16))
        turf = float(((g>b+10) & (g>r-12) & (g>60)).mean())
        if turf < .7:
            continue
        pixel = (centers[i]+.5)*ratio + [-.5, top-.5]
        field = h.to_field([pixel])[0]
        if 0 <= field[0] <= 120 and 0 <= field[1] <= 53.4:
            bbox = (x*ratio, y*ratio+top, (x+dx)*ratio, (y+dy)*ratio+top)
            found.append(Sighting(frame, tuple(map(float,pixel)), tuple(map(float,field)),
                                  tuple(map(round,bbox)), turf))
    return state, found


def detect(frames, boxes_by_frame, registration, fps, audit=None):
    pool, motion = {}, {}
    previous = None
    for frame, image in frames.items():
        homography = registration.at(frame)
        if homography is not None:
            boxes = boxes_by_frame.get(frame, [])
            pool[frame] = candidates(image, boxes, homography, frame)
            previous, motion[frame] = _moving(image, boxes, homography, frame, previous)
    flights = link(pool, fps, audit=audit)
    # A short snap crosses less field than a pass. Demand more independent
    # sightings, nearly uninterrupted motion and a smooth path. The second
    # detector never duplicates a flight already confirmed by colour.
    occupied = {p.frame: p for group in flights for p in group}
    added = 0
    for group in link(motion, fps, min_sightings=7, min_span=2.):
        times = np.array([p.frame for p in group]) - group[0].frame
        if len(group) < .85*(times[-1]+1) or np.median([p.confidence for p in group]) < .8:
            continue
        xy = np.array([p.field for p in group])
        fit = np.polynomial.polynomial.polyfit(times, xy, 2)
        residual = xy - np.polynomial.polynomial.polyval(times, fit).T
        if np.max(np.linalg.norm(residual, axis=1)) > .28:
            continue
        if any(p.frame in occupied and np.linalg.norm(np.subtract(
                p.field, occupied[p.frame].field)) < .6 for p in group):
            continue
        flights.append(group)
        added += 1
    if audit is not None:
        audit.update(confirmedFlights=len(flights), motionOnlyFlights=added,
                     motionCandidates=sum(map(len,motion.values())))
    return sorted(flights, key=lambda group: group[0].frame)


def write_preview(path, frames, observations, registration, fps, slow_factor=.2):
    """A slow-motion source-video proof, with a magnified crop of each sighting."""
    import cv2
    from pathlib import Path
    from .verify import draw_ball_sighting

    path = Path(path)
    if not observations:
        return None
    first = max(min(frames), min(observations) - round(.4 * fps))
    last = min(max(frames), max(observations) + round(.4 * fps))
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 15, (1280, 720))
    try:
        for i in range(round((last-first+1) / fps / slow_factor * 15)):
            source = min(last, first + round(i * fps * slow_factor / 15))
            if source not in frames:
                continue
            original = frames[source]
            image = original.copy()
            seen = draw_ball_sighting(image, source, observations, registration.at(source), fps)
            image = cv2.resize(image, (1280, 720))
            cv2.rectangle(image, (0, 0), (1280, 91), (20, 28, 20), -1)
            cv2.putText(image, "BALL TRACKING  /  0.2x speed", (25, 35), 0, .9, (240, 245, 240), 2, cv2.LINE_AA)
            caption = "Visible football: pixel measurement" if seen else "Ball occluded / no direct measurement"
            cv2.putText(image, caption, (25, 69), 0, .65, (90, 255, 140) if seen else (200, 210, 200), 1, cv2.LINE_AA)
            cv2.putText(image, f"Source frame {source}", (1000, 35), 0, .6, (220, 230, 220), 1, cv2.LINE_AA)
            if seen:
                x, y = map(round, observations[source]["pixel"])
                crop = original[max(0, y-65):y+65, max(0, x-100):x+100].copy()
                crop = cv2.resize(crop, (400, 260))
                cv2.rectangle(image, (851, 441), (1256, 706), (90, 255, 140), 2)
                image[444:704, 854:1254] = crop
                cv2.putText(image, "ACTUAL PIXELS / 2x", (862, 470), 0, .55, (90, 255, 140), 1, cv2.LINE_AA)
            writer.write(image)
    finally:
        writer.release()
    return path
