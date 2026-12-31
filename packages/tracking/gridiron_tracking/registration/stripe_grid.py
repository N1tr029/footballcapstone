"""Recover a field grid from faint stripes and repeated one-yard hash marks."""
from __future__ import annotations

import subprocess

import numpy as np

# Respect the tighter spacing of pro hashes even in a wide camera view.
MIN_ROW_GAP = .06


def _markings(image, *, boundary=False):
    """Use local contrast on both sides of a stripe, even on shaded turf."""
    import cv2
    width = image.shape[1]
    turf = cv2.inRange(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), (25, 35, 35), (95, 255, 255))
    green = cv2.dilate(turf, np.ones((3, 3), np.uint8))
    # The weaker of red/blue excludes the TV's yellow and blue overlays.
    value = cv2.min(image[:, :, 0], image[:, :, 2])
    distance = max(6, round(width / 150))
    back = cv2.max(np.roll(value, distance, 1), np.roll(value, -distance, 1))
    # An end zone may be painted a solid color on the far side of a line.
    combine = cv2.bitwise_or if boundary else cv2.bitwise_and
    grass = combine(np.roll(green, distance, 1), np.roll(green, -distance, 1))
    ink = cv2.bitwise_and(grass, cv2.inRange(cv2.subtract(value, back), 23, 255))
    ink[:, :distance] = ink[:, -distance:] = 0
    return ink


def _stripes(ink, max_slope=1.3):
    """Fit x = slope*y + offset to each continuous stripe, merging duplicates."""
    import cv2
    h, w = ink.shape
    segments = cv2.HoughLinesP(ink, 1, np.pi / 1440, int(h * .1),
                               minLineLength=h * .13, maxLineGap=h * .04)
    if segments is None:
        return []
    result = []
    y = np.arange(h)
    offsets = np.arange(-5, 6)
    for x1, y1, x2, y2 in segments.reshape(-1, 4)[:80]:
        if abs(y2 - y1) < h * .1 or abs(x2 - x1) > abs(y2 - y1) * max_slope:
            continue
        slope = (x2 - x1) / (y2 - y1)
        intercept = x1 - slope * y1
        if any(abs((slope - a) * h / 2 + intercept - b) < w * .012 for a, b, _ in result):
            continue
        for _ in range(2):
            xs = np.rint(y * slope + intercept).astype(int)[:, None] + offsets
            on = ink[y[:, None], np.clip(xs, 0, w-1)] > 0
            keep = on.any(axis=1)
            if keep.sum() < h * .21:
                break
            center = (on[keep] * xs[keep]).sum(axis=1) / on[keep].sum(axis=1)
            slope, intercept = np.polyfit(y[keep], center, 1)
        else:
            result.append((slope, intercept, int(keep.sum())))
    return sorted(result, key=lambda p: p[0] * h / 2 + p[1])


def _ticks(ink, *, oblique=False, partial=False):
    """Find rows of short hash strokes on grass without assuming level or zoom."""
    import cv2
    h, w = ink.shape
    _, _, stats, centers = cv2.connectedComponentsWithStats(ink)
    _, _, dx, dy, area = stats.T
    aspect = 2.5 if oblique else 1.7
    mask = ((dy >= h * .005) & (dy <= h * .038) & (dx < w * .024) &
            (dx <= aspect * dy) & (area >= 8) & (area < h * w * .0005))
    points = centers[mask]
    minimum = 4 if partial else 6
    if len(points) < minimum:
        return []
    u, v = points.T
    tol = max(3, round(h * .005))
    found = []
    cropped = []
    limit = .30 if oblique else .15
    for slope in np.arange(-limit, limit + .001, tol / w):
        rows = np.rint((v - slope*u) / (2 * tol)).astype(int)
        bins = np.bincount(rows - rows.min())
        for index in np.flatnonzero(bins >= minimum):
            keep = rows == index + rows.min()
            spread = np.ptp(u[keep])
            if spread < w * (.13 if partial else .19):
                continue
            target = cropped if partial and (keep.sum() < 6 or spread < .19*w) else found
            a, b = np.polyfit(u[keep], v[keep], 1)
            keep = np.abs(v - a*u - b) < tol
            if keep.sum() < minimum:
                continue
            target.append((a, b, points[keep]))
    result = []
    # Preserve complete row candidates before considering shorter seeds.
    ranked = [row for group in (found, cropped)
              for row in sorted(group, key=lambda item: -len(item[2]))]
    for a, b, pts in ranked:
        if all(abs((a - c) * w/2 + b - d) > h * MIN_ROW_GAP for c,d,_ in result):
            result.append((a, b, pts))
    return sorted(result, key=lambda row: row[0] * w/2 + row[1])


def _sequence(lines, height, width):
    """Select consecutive five-yard stripes from a common vanishing point."""
    best = []
    for i, first in enumerate(lines):
        for j in range(i + 1, len(lines)):
            other = lines[j]
            slope = other[0] - first[0]
            gap = other[1] - first[1] + height/2 * slope
            if not width * .06 < gap < width * .38 or not 0 < slope < .48:
                continue
            run = [first, other]
            for candidate in lines[j+1:]:
                ds = candidate[0] - run[-1][0]
                dx = candidate[1] - run[-1][1] + height/2 * ds
                if dx > gap * 1.12:
                    break
                if dx > gap * .88 and abs(ds - slope) < .09:
                    run.append(candidate)
                    gap, slope = dx, ds
            if (len(run), sum(p[2] for p in run)) > (len(best), sum(p[2] for p in best)):
                best = run
    return best


def _cross(stripes, row):
    slope, offset = row[:2]
    return np.array([((a*offset + b)/(1 - a*slope), (slope*b + offset)/(1 - a*slope))
                     for a, b, _ in stripes])


def _supported(stripes, ticks, height, width, *, partial=False):
    """Retain regularly spaced strokes between the stripes, excluding logos."""
    rows = []
    assigned = set()
    for row in sorted(ticks, key=lambda item: -len(item[2])):
        x = _cross(stripes, row)[:, 0]
        # A diagonal through two dense rows can pick up the same six ticks.
        # Require independent support before considering a third row.
        pts = np.array([p for p in row[2] if tuple(p) not in assigned])
        minimum, fraction = (4, .35) if partial else (6, .45)
        if len(pts) < minimum or np.any(np.diff(x) <= 0):
            continue
        i = np.clip(np.searchsorted(x, pts[:, 0]) - 1, 0, len(x)-2)
        coordinate = 5 * (i + (pts[:, 0] - x[i]) / (x[i+1] - x[i]))
        yard = np.rint(coordinate).astype(int)
        mask = (yard % 5 != 0) & (np.abs(coordinate - yard) < .14)
        _, unique = np.unique(yard[mask], return_index=True)
        points = pts[mask][unique]
        if len(points) < minimum or len(points) < len(pts) * fraction:
            continue
        a, b = np.polyfit(*points.T, 1)
        residual = np.abs(points[:, 1] - a * points[:, 0] - b)
        if np.median(residual) < .004 * height:
            rows.append((a, b, points))
            assigned.update(map(tuple, points))
    return sorted(rows, key=lambda r: r[0] * width/2 + r[1])


def grid(image):
    ink = _markings(image)
    h, w = ink.shape
    stripes = _sequence(_stripes(ink), h, w)
    ticks = _supported(stripes, _ticks(ink), h, w) if len(stripes) >= 4 else []
    return stripes, ticks


def _alternate_grid(image):
    """Follow steep stripes or a colored boundary without admitting lone edges."""
    ink = _markings(image)
    h, w = ink.shape
    stripes = _sequence(_stripes(ink, 2.2), h, w)
    extended = False
    if len(stripes) == 3:
        # Only add a detected boundary if it continues the spacing and
        # vanishing point of three independently measured interior stripes.
        edges = _stripes(_markings(image, boundary=True), 2.2)
        candidates = []
        for edge in edges:
            for side, run in (("left", [edge, *stripes]), ("right", [*stripes, edge])):
                if edge[2] >= .35*h and len(_sequence(run, h, w)) == 4:
                    candidates.append((edge[2], run, side))
        if candidates:
            _, stripes, extended = max(candidates, key=lambda item: item[0])
    if len(stripes) < 4:
        return [], [], False
    rows = _ticks(ink, oblique=True)
    return stripes, _supported(stripes, rows, h, w), extended


def _read_numbers(image, boxes, native, *, close=False):
    import cv2
    from ..jerseys import read_crop

    height, width = image.shape[:2]
    for far, top in ((True, 0), (False, .63)):
        start, stop = round(height*top), round(height*(top + .35))
        region = image[start:stop]
        if far:
            region = region[::-1, ::-1]
        for stretch in ((4, 3, 2) if close and not far else (4, 3)):
            try:
                marks = read_crop(cv2.resize(region, None, fx=1, fy=stretch), native=native)
            except subprocess.TimeoutExpired:
                return
            for m in marks:
                if m["number"] not in (10, 20, 30, 40, 50) or m["confidence"] < .85:
                    continue
                # A zoomed two-digit marking can include the directional arrow.
                maximum = .25 if m.get("height", 0) >= .13 else .19
                if not .025 <= m.get("width", 0) <= maximum:
                    continue
                x, y = m["x"] + m["width"]/2, m["y"] + m["height"]/2
                if far:
                    x, y = 1-x, 1-y
                x, y = width*x, start+(stop-start)*y
                if not any(a <= x <= c and b <= y <= d for a, b, c, d in boxes):
                    mark = dict(number=m["number"], pixel=[x, y], row="far" if far else "near")
                    if m["width"] > .19:
                        mark["wideCrop"] = True
                    yield mark


def _maps(stripes, ticks, shape, level):
    """Estimate depth from each pair of hash rows. OCR will check the number inset."""
    import cv2
    from itertools import combinations
    from ..field import NFL, NCAA, HIGH_SCHOOL
    from .homography import Homography

    height, width = shape[:2]
    for far, near in combinations(ticks, 2):
        gap = (near[0] - far[0])*width/2 + near[1] - far[1]
        if not MIN_ROW_GAP*height < gap < .52*height:
            continue
        pixels = np.vstack([_cross(stripes, row) for row in (far, near)])
        for name, spec in (("nfl", NFL), ("college", NCAA), ("high_school", HIGH_SCHOOL)):
            if level and level != name:
                continue
            # A tick is two feet long. Measure its center, not its outside edge.
            inset = spec.hash_inset + 1/3
            field = np.array([(5*i, y) for y in (spec.width-inset, inset) for i in range(len(stripes))])
            matrix, _ = cv2.findHomography(field, pixels, 0)
            if matrix is None:
                continue
            h = Homography(matrix)
            residual = np.linalg.norm(h.to_image(field) - pixels, axis=1)
            if not np.isfinite(residual).all() or residual.max() > width * .008:
                continue
            yield name, spec, h, field, pixels, [len(far[2]), len(near[2])]


def _offsets(h, spec, readings, line_count):
    """Resolve mirrored numerals, including views that straddle midfield."""
    from collections import defaultdict
    support = defaultdict(dict)
    points = h.to_field([r["referencePixel"] for r in readings])
    for (x, y), mark in zip(points, readings):
        expected = spec.number_inset + 1
        if mark["row"] == "far":
            expected = spec.width - expected
        if not np.isfinite([x, y]).all():
            continue
        stripe = 5 * round(x / 5)
        error = float(np.hypot(x-stripe, y-expected))
        if error > 1.45:
            continue
        number = mark["number"]
        for target in {10+number, 110-number}:
            offset = target - stripe
            if offset < 10 or offset + 5*(line_count-1) > 110:
                continue
            key = mark["frame"], stripe, mark["row"]
            if key not in support[offset] or error < support[offset][key][0]:
                support[offset][key] = (error, mark)
    for offset, evidence in support.items():
        # A second OCR crop of the same frame is not independent support.
        if not any(len({k[0] for k in evidence if k[1] == stripe}) >= 2
                   for stripe in {k[1] for k in evidence}):
            continue
        yield offset, list(evidence.values()), len({k[1] for k in evidence})


def _goal_edge(image, h, spec):
    """Check for a painted goal stripe and the end of the one-yard ticks."""
    import cv2
    height, width = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    green = cv2.inRange(hsv, (25, 35, 40), (95, 255, 255))
    # Sample the same cross-field locations on either side of the boundary.
    for goal, direction in [(spec.goal_a, 1), (spec.goal_b, -1)]:
        stations = np.arange(5, spec.width-5, .5)
        depths = np.array([-6, -4, -2, -1, 1, 2, 4, 6, 0])
        x, y = np.meshgrid(goal + direction*depths, stations)
        pixels = h.to_image(np.column_stack((x.ravel(), y.ravel()))).reshape(*x.shape, 2)
        px, py = np.moveaxis(np.rint(pixels), -1, 0)
        valid = ((px >= 0) & (px < width) & (py >= 0) & (py < height)).all(axis=1)
        if valid.sum() < 26:
            continue
        u, v = px[valid].astype(int), py[valid].astype(int)
        grass = green[v, u] > 0
        # The edge itself must be visible where the field fit predicts it.
        paint = cv2.inRange(hsv, (0, 0, 120), (179, 105, 255))
        edge = cv2.dilate(paint, np.ones((9, 9), np.uint8))[v[:, -1], u[:, -1]]
        if grass[:, 4:8].mean() < .68 or np.mean(edge > 0) < .55:
            continue
        # Lettered end zones can be green too. Look for the abrupt end of
        # both rows of hashes, with enough visible grass beyond the goal to
        # distinguish a real boundary from cropping.
        ink = cv2.dilate(_markings(image), np.ones((9, 9), np.uint8))
        hashes = [spec.hash_inset + 1/3, spec.width - spec.hash_inset - 1/3]
        def ticks(side):
            points = [[goal+side*direction*i, y] for i in range(1, 10) if i != 5 for y in hashes]
            u, v = np.rint(h.to_image(points)).T
            visible = (u >= 0) & (v >= 0) & (u < width) & (v < height)
            return ink[v[visible].astype(int), u[visible].astype(int)] > 0

        inside, outside = ticks(1), ticks(-1)
        if (len(inside) >= 10 and len(outside) >= 10 and inside.mean() >= .65
                and outside.mean() <= .15 and grass[:, :4].mean() < .85):
            return goal
    return None


def _interior_turf(image, h, spec):
    """Measure visible one-yard cell centers, excluding paint on the goal line.

    In a tight end zone shot, the white goal line itself can account for a
    quarter of the coarse field samples. The remaining test still includes
    both sidelines, all visible players, logos and graphics.
    """
    from .lines import turf_mask

    field = np.mgrid[spec.goal_a+.5:spec.goal_b:1, .5:spec.width:1].reshape(2, -1).T
    u, v = np.rint(h.to_image(field)).T
    height, width = image.shape[:2]
    visible = (u >= 0) & (v >= 0) & (u < width) & (v < height)
    if visible.sum() < 150:
        return 0.
    samples = turf_mask(image)[v[visible].astype(int), u[visible].astype(int)]
    return float(np.mean(samples > 0))


def _place(image, stripes, ticks, readings, level, *, extended=False):
    from types import SimpleNamespace
    from .homography import Homography
    from .vision import AutoRegistration, paint_alignment, sanity_problems, turf_overlap

    options = []
    for name, spec, base, field, pixels, counts in _maps(stripes, ticks, image.shape, level):
        for offset, votes, distinct in _offsets(base, spec, readings, len(stripes)):
            h = Homography(base.H @ np.array([[1., 0., -offset], [0., 1., 0.], [0., 0., 1.]]))
            pairs = list(zip((field + [offset, 0]).tolist(), pixels.tolist()))
            # Pro hashes alone span less than ten yards. Include the observed
            # numerals that independently constrained the selected field depth.
            for _, mark in votes:
                u, v = mark["referencePixel"]
                x = h.to_field([[u, v]])[0, 0]
                y = spec.number_inset + 1
                pairs.append(([5 * round(x / 5), spec.width - y if mark["row"] == "far" else y], [u, v]))
            if sanity_problems(h, image.shape[1::-1], spec, pairs):
                continue
            need_goal = bool(extended) or distinct == 1
            goal = _goal_edge(image, h, spec) if need_goal else None
            if need_goal and goal is None:
                continue
            if extended and goal != (offset if extended == "left" else offset + 5 * (len(stripes) - 1)):
                continue
            score = paint_alignment(image, h, spec)
            if not np.isfinite(score) or score < 1.6:
                continue
            turf = _interior_turf(image, h, spec) if extended else turf_overlap(image, h, spec)
            if turf < .75:
                continue
            rank = (distinct, len(votes), min(counts), -np.mean([v[0] for v in votes]))
            result = AutoRegistration(homography=h, spec=spec, correspondences=pairs,
                                      reading=SimpleNamespace(level=name), verdict="good",
                                      paint=score, turf=turf, notes=["five-yard stripes and both hash rows"])
            result.evidence = {"method": "stripe grid", "numbers": [m for _, m in votes],
                               "hashCounts": counts, "stripeCount": len(stripes), "goalEdge": goal,
                               "numberResidualYards": round(float(-rank[-1]), 3)}
            if extended:
                result.evidence.update(boundaryStripe=extended, turfSampling="one-yard cell centers")
            options.append((rank, offset, result))
    if options:
        options.sort(key=lambda row: row[0], reverse=True)
        rank, offset, result = options[0]
        if not any(other[0][:2] == rank[:2] and other[1] != offset for other in options[1:]):
            return result


def calibrate(frames, boxes, *, fps, cache_dir, level=None, log=lambda *a: None):
    """Bounded local fallback for wide shots whose long stripes are too faint for white OCR."""
    from ..jerseys import native_binary, native_session
    from .paint_auto import image_registration
    from .homography import transform

    order = sorted(frames)
    corners = []
    with native_session(native_binary(cache_dir)) as native:
        tries = 0
        for second in (0, .4, 1., 2., 3., 5., 8.):
            index = round(second*fps)
            if index >= len(order):
                break
            anchor = order[index]
            image = frames[anchor]
            stripes, ticks = grid(image)
            if len(stripes) == 3 and len(corners) < 3:
                corners.append((index, stripes))
            if not native:
                continue
            extended = False
            if len(ticks) < 2 and (len(stripes) >= 3 or (
                    len(stripes) == 2 and max(abs(a) for a, _, _ in stripes) > .8)):
                stripes, ticks, extended = _alternate_grid(image)
            if len(ticks) < 2:
                continue
            tries += 1
            readings = []
            for delay in (0, .2, .5):
                j = index + max(int(delay > 0), round(fps*delay))
                if j >= len(order):
                    break
                frame = order[j]
                current = frames[frame]
                mask = boxes.get(frame, [])
                motion = np.eye(3) if j == index else image_registration(
                    current, image, mask, boxes.get(anchor, []))
                if motion is None:
                    continue
                for mark in _read_numbers(current, mask, native, close=extended):
                    point = transform(motion, [mark["pixel"]])[0]
                    if np.isfinite(point).all():
                        readings.append(dict(mark, frame=frame, referencePixel=point.tolist()))
                if len({p["frame"] for p in readings}) < 2:
                    continue
                # Preserve a confirmed ordinary fit before considering readings
                # with a wide bounding box from a very close camera.
                ordinary = [r for r in readings if not r.get("wideCrop")]
                result = None
                if len({r["frame"] for r in ordinary}) >= 2:
                    result = _place(image, stripes, ticks, ordinary, level, extended=extended)
                if result is None and len(ordinary) != len(readings):
                    result = _place(image, stripes, ticks, readings, level, extended=extended)
                if result:
                    result.frame = anchor
                    result.evidence["referenceSourceFrame"] = anchor
                    log(f"    matched {len(stripes)} stripes and two hash rows at frame {anchor}")
                    return result
            if tries >= 2:
                break
    if corners:
        from .corner_grid import confirm_corner
        return confirm_corner(frames, boxes, order, corners, fps, level, log)
    return None
