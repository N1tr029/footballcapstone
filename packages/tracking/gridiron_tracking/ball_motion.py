"""Conservative airborne football sightings from colour and temporal motion.

Brown pixels alone are not evidence: skin, helmets and broadcast graphics share
that colour. Flights must start over turf, outside person boxes, and form a
sustained moving trajectory after camera compensation. A masked approach
needs a matching isolated silhouette. Occlusions are left unknown.
A dark ball blurred into green turf can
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

    @property
    def area(self):
        left, top, right, bottom = self.bbox
        return (right-left)*(bottom-top)

    def to_json(self):
        return asdict(self)


def candidates(image, boxes, homography, frame, *, ratio=1.):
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
    out = []
    # Thin brown compression fringes along diagonal stripes can have the
    # same bounding box and apparent motion as a football during a pan.
    # The colour mask is sparse. Inspect only plausible component crops
    # rather than computing an integer label and statistics at every pixel.
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if not (2*w >= h and w <= 3*h and h >= 5*scale and w >= 6*scale
                and w*h <= 1625*scale**2):
            continue
        patch = mask[y:y+h, x:x+w]
        moments = cv2.moments(patch, binaryImage=True)
        area = moments["m00"]
        if not max(.4*w*h, 20*scale**2) <= area <= 650*scale**2:
            continue
        px, py = x+moments["m10"]/area, y+moments["m01"]/area
        cx, cy = round(px), round(py)
        radius = max(1, min(3, round(.2 * min(w, h))))
        core = mask[max(0, cy-radius):cy+radius+1, max(0, cx-radius):cx+radius+1]
        if 2 * np.count_nonzero(core) <= core.size:
            continue
        y += top
        pixel = ((px+.5)*ratio-.5, (py+top+.5)*ratio-.5)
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
        bbox = tuple(round(float(v)*ratio) for v in (x,y,x+w,y+h))
        out.append(Sighting(frame, tuple(map(float, pixel)), tuple(map(float, xy)),
                            bbox, float(turf.mean())))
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
                prediction_gate = 40 * dt + .35 if len(history) < 2 else max(.8, 25 * dt)
                if displacement <= 40 * dt + .35 and residual <= prediction_gate and .35 < point.area/last.area < 2.8:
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


def _highlights(gray, bg, small, boxes, h, frame, ratio, top):
    """Measure small bright moving highlights on low-contrast turf."""
    import cv2

    mask = (cv2.inRange(cv2.subtract(gray, bg), 11, 255)
            & cv2.inRange(gray, 55, 155) & cv2.inRange(bg, 38, 90))
    for left, upper, right, lower in boxes:
        cv2.rectangle(mask, (round(left), round(upper)-top),
                      (round(right), round(lower)-top), 0, -1)
    # Remove single-pixel compression noise before enumerating contours.
    clean = cv2.erode(mask, np.ones((2, 2), np.uint8))
    contours = cv2.findContours(clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    found = []
    for contour in contours:
        x, y, w, v = cv2.boundingRect(contour)
        if w < 2 or v < 2 or w > 15 or v > 13 or w > 4*v or v > 2*w:
            continue
        # Undo the one-pixel erosion for the source-space measurement.
        x, y, w, v = x-1, y-1, w+1, v+1
        pad = 6
        if x < pad or y < pad or x+w+pad >= gray.shape[1] or y+v+pad >= gray.shape[0]:
            continue
        area = cv2.countNonZero(mask[y:y+v, x:x+w])
        if area < max(.38*w*v, 8):
            continue
        b, g, r = cv2.split(small[y-pad:y+v+pad, x-pad:x+w+pad].astype(np.int16))
        turf = float(((g > b+6) & (g > r-6) & (g > 40)).mean())
        if turf < .88:
            continue
        surrounding = cv2.mean(gray[y-pad:y+v+pad, x-pad:x+w+pad])[0]
        peak = cv2.minMaxLoc(gray[y:y+v, x:x+w])[1]
        if peak < surrounding+10:
            continue
        pixel = ((x+.5*w)*ratio-.5, (y+top+.5*v)*ratio-.5)
        field = h.to_field([pixel])[0]
        if 0 <= field[0] <= 120 and 0 <= field[1] <= 53.4:
            bbox = tuple(map(round, (x*ratio, (y+top)*ratio, (x+w)*ratio, (y+v+top)*ratio)))
            found.append(Sighting(frame, pixel, tuple(map(float, field)), bbox, turf))
    return found


def _moving(image, boxes, h, frame, previous, ratio, rim, highlights=None):
    """Find compact dark objects newly covering turf, without relying on hue."""
    import cv2

    height, width = image.shape[:2]
    top = int(height * .1)
    if width < 320 or height < 20 or height > 2880:
        return None, []
    small = image[top:int(height*.77)]
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    view = np.array([[ratio, 0, 0], [0, ratio, top*ratio], [0, 0, 1.]])
    state = (frame, gray, h, view)
    if previous is None or frame != previous[0]+1:
        return state, []
    try:
        inverse = np.array([[1./ratio,0,0],[0,1./ratio,-top],[0,0,1.]])
        warp = inverse @ h.H @ previous[2].H_inv @ previous[3]
    except np.linalg.LinAlgError:
        return state, []
    background = cv2.warpPerspective(previous[1], warp, gray.shape[::-1], flags=cv2.INTER_NEAREST)
    # A dark football may be nearly indistinguishable from shaded grass.
    # Test for its moving seam only when dark turf is actually present.
    if highlights is not None:
        probe = small[::24, ::24]
        b,g,r = cv2.split(probe)
        if np.count_nonzero((g > b) & (g > r) & (g < 100)) > .25*g.size:
            highlights.extend(_highlights(gray, background, small, boxes, h, frame, ratio, top))
    mask = cv2.inRange(cv2.subtract(background, gray), 18, 255) & cv2.inRange(gray, 8, 110)
    # Skip the player's core. A stale mask can overlap a true free ball
    # along its edge during a pan, so examine that margin separately.
    core = np.zeros_like(mask)
    for left, top_box, right, bottom in boxes:
        pad = .3*(right-left)
        cv2.rectangle(core, (int(left+pad), int(top_box-top)),
                      (int(right-pad), int(bottom-top)), 1, -1)
    _, _, stats, centers = cv2.connectedComponentsWithStatsWithAlgorithm(mask, 8, cv2.CV_32S, cv2.CCL_GRANA)
    _, _, w, v, area = stats[1:].T
    usable = ((area >= .42*w*v) & (area >= 9) & (area <= 150)
              & (1.7*w >= v) & (w <= 3.5*v) & (v >= 4) & (w >= 4))
    found = []
    indices = np.flatnonzero(usable)+1
    centers_xy = np.rint(centers[indices]).astype(np.int32)
    for i, (cx, cy) in zip(indices.tolist(), centers_xy.tolist()):
        x, y, dx, dy, _ = stats[i].tolist()
        pad = max(4, round(.6*max(dx,dy)))
        if (core[cy,cx] or x < pad or y < pad or x+dx+pad >= gray.shape[1] or y+dy+pad >= gray.shape[0]
                or cv2.countNonZero(mask[cy-1:cy+2,cx-1:cx+2]) < 4 or cv2.minMaxLoc(gray[y:y+dy,x:x+dx])[0] > 97):
            continue
        b, g, r = cv2.split(small[y-pad:y+dy+pad,x-pad:x+dx+pad].astype(np.int16))
        turf = float(((g>b+10) & (g>r-12) & (g>60)).mean())
        if turf < .7:
            continue
        pixel = (centers[i]+[.5,top+.5])*ratio-.5
        field = h.to_field([pixel])[0]
        if 0 <= field[0] <= 120 and 0 <= field[1] <= 53.4:
            bbox = (x*ratio, (y+top)*ratio, (x+dx)*ratio, (y+dy+top)*ratio)
            point = Sighting(frame, tuple(map(float,pixel)), tuple(map(float,field)),
                             tuple(map(round,bbox)), turf)
            if any(l <= cx <= r and t <= cy+top <= b for l,t,r,b in boxes):
                rim.append(point)
            else:
                found.append(point)
    return state, found


def _extend(flight, bursts, rim, fps):
    """Recover a blurred release across blockers and the last visible approach.

    Neither a short burst nor a moving object inside a person box can start a
    flight. A join needs a single smooth arc in camera-compensated coordinates.
    Only measured components are appended. Never fill frames behind blockers.
    """
    first = flight[0]
    options = []
    for burst in bursts:
        if len(burst) < 3:
            continue
        gap = first.frame - burst[-1].frame
        if not 0 < gap <= round(.18*fps):
            continue
        # The linker can bridge a missing observation. Test only the last
        # uninterrupted run leading into this flight. Never fill the break
        # or try shorter alternatives to improve the fit.
        start = len(burst)-1
        while start and burst[start-1].frame + 1 == burst[start].frame:
            start -= 1
        burst = burst[start:]
        if len(burst) < 3 or np.median([p.confidence for p in burst]) < .8:
            continue
        combined = burst + flight
        t = np.array([p.frame-first.frame for p in combined])/fps
        xy = np.array([p.field for p in combined])
        elapsed = np.diff(t)
        speeds = np.linalg.norm(np.diff(xy, axis=0), axis=1)/elapsed
        if speeds.max() > 40 or speeds.min() < 6:
            continue
        fit = np.polyfit(t, xy, 2)
        if np.linalg.norm(np.polyval(fit, t[:,None])-xy, axis=1).max() <= .20:
            options.append(combined)
    if len(options) == 1:
        flight = options[0]
    # Person masks can lag a fast pan by a frame. Check only one additional
    # image, and require an isolated, size-matched silhouette against turf.
    last = flight[-1]
    if not rim.get(last.frame+1):
        return flight
    tail = flight[-6:]
    t = [p.frame-last.frame for p in tail]
    expected = np.polyval(np.polyfit(t, [p.field for p in tail], 2), 1.)
    size = np.median([p.area for p in tail])
    matches = [p for p in rim[last.frame+1]
               if .45*size <= p.area <= 2.2*size
               and np.linalg.norm(np.subtract(p.field, last.field))*fps <= 40
               and np.linalg.norm(p.field-expected) < .16]
    return flight + matches if len(matches) == 1 else flight


def _release_bursts(first, motion, rim, fps, occupied):
    """Allow a release to touch a lagging mask only in its first image.

    Require two or more consecutive uncovered silhouettes after it. The
    usual speed, density, uniqueness and joint arc tests still apply.
    """
    openings = []
    for i in range(first-round(.18*fps)-2, first-2):
        if not rim.get(i) or not motion.get(i+1) or not motion.get(i+2):
            continue
        pool = {i: rim[i], i+1: motion[i+1], i+2: motion[i+2]}
        if occupied.isdisjoint(pool):
            openings.extend(link(pool, fps, min_sightings=3, min_span=1.))
    return openings


def _preflight(arc, pixels, boxes, camera, fps):
    """Confirm one extra release silhouette when a moving leg joined its mask.

    Search only at the edge of a person box and only before a smooth flight.
    A projected fit is never returned. The new center must be a compact dark
    component against turf, absent in both camera-aligned neighbor frames.
    """
    import cv2

    start = arc[:7]
    if len(start) < 7 or start[-1].frame - start[0].frame != 6:
        return None
    f = start[0].frame - 1
    if not boxes.get(f) or f-1 not in pixels or f not in pixels or f+1 not in pixels:
        return None
    model = camera.at(f)
    if not hasattr(model, "to_image"):
        return None
    xy = np.array([p.field for p in start])
    t = np.arange(7)
    fit = np.polyfit(t, xy, 2)
    if np.linalg.norm(np.polyval(fit, t[:,None])-xy, axis=1).max() > .12:
        return None
    expected = np.polyval(fit, -1.)
    pixel = model.to_image([expected])[0]
    if not np.isfinite(pixel).all():
        return None
    x, y = map(round, pixel)
    touching = [(l,r) for l,u,r,b in boxes[f] if l<=x<=r and u<=y<=b]
    if not touching or any(l+.25*(r-l)<x<r-.25*(r-l) for l,r in touching):
        return None
    size = np.median([p.area for p in start])
    if not 36 <= size <= 1600:
        return None
    half = round(1.5*np.sqrt(size))
    image = pixels[f]
    height, width = image.shape[:2]
    if not (half <= x < width-half and .1*height+half <= y < .77*height-half):
        return None
    patch = image[y-half:y+half+1,x-half:x+half+1]
    gray = cv2.cvtColor(patch,cv2.COLOR_BGR2GRAY)
    offset = np.array([[1.,0,half-x],[0,1.,half-y],[0,0,1.]])
    neighbors = []
    for j in (f-1,f+1):
        other = camera.at(j)
        if other is None:
            return None
        transform = offset @ model.H @ other.H_inv
        tile = cv2.warpPerspective(pixels[j],transform,gray.shape[::-1])
        neighbors.append(cv2.cvtColor(tile,cv2.COLOR_BGR2GRAY))
    diff = cv2.subtract(cv2.min(*neighbors), gray)
    mask = cv2.inRange(diff,18,255) & cv2.inRange(gray,8,97)
    _, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    matches = []
    for (u,v,w,h,n), (cx,cy) in zip(stats[1:].tolist(),centers[1:].tolist()):
        if (not .40*size <= w*h <= 2*size or n < .48*w*h or not .55*h <= w <= 2.5*h
                or (cx-half)**2+(cy-half)**2 > .16*size or not mask[round(cy),round(cx)]
                or cv2.minMaxLoc(diff[v:v+h,u:u+w])[1]<32):
            continue
        pad = round(.5*np.sqrt(size))
        if min(u,v,2*half-u-w,2*half-v-h)<pad:
            continue
        b,g,r = cv2.split(patch[v-pad:v+h+pad,u-pad:u+w+pad].astype(np.int16))
        turf = float(((g>b+10) & (g>r-12) & (g>60)).mean())
        if turf < .80:
            continue
        center = (x+cx-half,y+cy-half)
        field = model.to_field([center])[0]
        if (not 0 <= field[0] <= 120 or not 0 <= field[1] <= 53.4
                or np.linalg.norm(field-expected) > .16
                or not 6 <= np.linalg.norm(field-xy[0])*fps <= 40):
            continue
        left, top = x+u-half,y+v-half
        matches.append(Sighting(f, center, tuple(map(float,field)),(left,top,left+w,top+h),turf))
    return matches[0] if len(matches)==1 else None


def detect(frames, boxes_by_frame, registration, fps, audit=None):
    parts = measure(frames, boxes_by_frame, registration)
    # Only revisit already-decoded pixels. Never seek a streaming reader.
    context = (frames, boxes_by_frame, registration) if isinstance(frames,dict) else None
    return finalize([parts], fps, audit, context=context)


def measure(frames, boxes_by_frame, registration, *, start=None):
    """Measure a source-ordered chunk. Include the preceding frame for motion.

    When start is given, earlier pixels supply context only. No observations
    or confidence votes from the overlap are counted a second time.
    """
    import cv2

    pool, motion, rim, highlights = {}, {}, {}, {}
    previous = None
    for frame, image in frames.items():
        homography = registration.at(frame)
        if homography is not None:
            # Keep one common working resolution. Project only the component
            # centres back to the original image before testing field geometry.
            height, width = image.shape[:2]
            ratio = width / 960 if width >= 320 and height <= 3*width else 1.
            if ratio != 1.:
                if ratio == 2. and not height % 2 and height >= 128:
                    # For exact 2:1 scaling each output pixel reads only its
                    # own 2x2 source tile. Skip unused rows, including margins
                    # for both silhouette detection and the colour turf ring.
                    rows = height//2
                    lo, hi = int(rows*.1)-4, int(rows*.77)+4
                    small = np.empty((rows,960,3), dtype=image.dtype)
                    cv2.resize(image[2*lo:2*hi],(960,hi-lo),dst=small[lo:hi])
                    image = small
                else:
                    image = cv2.resize(image, (960, max(1, round(height/ratio))))
            boxes = (np.asarray(boxes_by_frame.get(frame, [])) / ratio).tolist()
            if start is not None and frame < start:
                previous, _ = _moving(image, boxes, homography, frame, None, ratio, [])
                continue
            pool[frame] = candidates(image, boxes, homography, frame, ratio=ratio)
            rim[frame] = []
            highlights[frame] = []
            previous, motion[frame] = _moving(image, boxes, homography, frame, previous, ratio, rim[frame], highlights[frame])
    return pool, motion, rim, highlights


def _bridge_highlights(highlights, fps, occupied):
    """Require two independent, aligned runs with a unique continuation."""
    segments = link(highlights, fps, min_sightings=4, min_span=.5)
    options = []
    for i, first in enumerate(segments):
        for second in segments[i+1:]:
            gap = second[0].frame-first[-1].frame
            if gap > .30*fps:
                break
            if gap <= 0:
                continue
            points = first + second
            frames = [p.frame for p in points]
            if (len(points) < 10 or len(points) < .40*(frames[-1]-frames[0]+1)
                    or not occupied.isdisjoint(range(frames[0], frames[-1]+1))):
                continue
            t = (np.array(frames)-frames[0])/fps
            xy = np.array([p.field for p in points])
            span = np.linalg.norm(xy[-1]-xy[0])
            if span < 3 or not 10 <= span/t[-1] <= 38:
                continue
            fit = np.polyfit(t, xy, 2)
            if np.linalg.norm(np.polyval(fit, t[:, None])-xy, axis=1).max() > .22:
                continue
            # Projected speed must remain plausible throughout the hidden part.
            velocity = fit[1] + 2*t[:, None]*fit[0]
            if np.linalg.norm(velocity, axis=1).max() > 40 or np.dot(velocity[0], velocity[-1]) <= 0:
                continue
            options.append(points)
    return [a for a in options if not any(a is not b and a[0].frame <= b[-1].frame
            and b[0].frame <= a[-1].frame for b in options)]


def finalize(parts, fps, audit=None, *, context=None):
    """Join disjoint measurement chunks and solve trajectories once for the shot."""
    pool, motion, rim, highlights = {}, {}, {}, {}
    for colors, moving, edges, bright in parts:
        if not pool.keys().isdisjoint(colors):
            raise ValueError("overlapping ball measurement chunks")
        pool.update(colors)
        motion.update(moving)
        rim.update(edges)
        highlights.update(bright)
    flights = link(pool, fps, audit=audit)
    # A short snap crosses less field than a pass. Demand more independent
    # sightings, nearly uninterrupted motion and a smooth path. The second
    # detector never duplicates a flight already confirmed by colour.
    occupied = {p.frame: p for group in flights for p in group}
    added = 0
    bursts = link(motion, fps, min_sightings=3, min_span=1.)
    for group in bursts:
        if len(group) < 7 or np.linalg.norm(np.subtract(group[-1].field,group[0].field)) < 2.:
            continue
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
    original_count = sum(map(len, flights))
    occupied_frames = {p.frame for group in flights for p in group}
    bursts = [burst for burst in bursts if not any(p.frame in occupied_frames for p in burst)]
    approaches = {i: [p for p in points if p.confidence >= .82] for i,points in rim.items()}
    extended = []
    for group in flights:
        opening = _release_bursts(group[0].frame, motion, rim, fps, occupied_frames)
        extended.append(_extend(group, bursts + opening, approaches, fps))
    flights = extended
    if context is not None:
        occupied = {p.frame for flight in flights for p in flight}
        for arc in flights:
            if arc[0].frame-1 not in occupied:
                point = _preflight(arc, *context, fps)
                if point is not None:
                    arc.insert(0,point)
    # Recover a flight broken by traffic or compression. Never create a
    # measurement at the missing frames. A single highlight is not evidence.
    occupied_frames = {p.frame for group in flights for p in group}
    new_flights = _bridge_highlights(highlights, fps, occupied_frames)
    if audit is not None:
        audit.update(confirmedFlights=len(flights)+len(new_flights), motionOnlyFlights=added,
                     recoveredSightings=sum(map(len, flights))-original_count,
                     highlightFlights=len(new_flights),
                     motionCandidates=sum(map(len,motion.values())))
    flights.extend(new_flights)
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
