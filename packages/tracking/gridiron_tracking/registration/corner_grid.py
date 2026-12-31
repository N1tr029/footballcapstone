"""Recover a cropped end zone from measured boundaries and partial hash rows."""
from __future__ import annotations

from itertools import combinations
from types import SimpleNamespace

import numpy as np

from ..field import HIGH_SCHOOL, NCAA, NFL
from . import stripe_grid as grid
from .homography import Homography, transform


def _sidelines(image):
    """Find a long edge with turf just below and a non-turf band above it."""
    import cv2

    h, w = image.shape[:2]
    lines = cv2.HoughLinesP(cv2.Canny(image, 40, 130), 1, np.pi/1440, round(w*.12),
                            minLineLength=w*.14, maxLineGap=w*.02)
    if lines is None:
        return []
    green = cv2.inRange(cv2.cvtColor(image, cv2.COLOR_BGR2HSV), (25, 35, 35), (95, 255, 255)) > 0
    samples = np.arange(0, w, 3)
    sides = []
    for x, y, u, v in lines.reshape(-1, 4)[:80]:
        if abs(u-x) <= abs(v-y)*4:
            continue
        slope = (v-y)/(u-x)
        offset = y-slope*x
        mid = slope*w/2+offset
        if not 0 < mid < h*.25 or any(abs(a*w/2+b-mid) < h*.008 for a, b in sides):
            continue
        rows = np.rint(slope*samples+offset).astype(int)
        above, below, inside = (green[np.clip(rows+int(d*h), 0, h-1), samples].mean()
                                for d in (-.015, .012, .04))
        if above < .42 and min(below, inside) > .5:
            sides.append((slope, offset))
            if len(sides) == 2:
                break
    return sides


def _back_lines(stripes, ink):
    """Look for an actual line two five-yard intervals beyond the goal."""
    h, w = ink.shape
    edges = grid._stripes(ink, 2.2)
    for sign, run in ((1, stripes), (-1, stripes[::-1])):
        goal, first = run[:2]
        slope = 3*goal[0]-2*first[0]
        offset = 3*goal[1]-2*first[1]
        gap = abs((first[0]-goal[0])*h/2 + first[1]-goal[1])
        for a, b, count in edges:
            if abs(a-slope) < .18 and abs((a-slope)*h/2+b-offset) < gap*.2:
                yield sign, [(a, b, count), *run]


def _yard_marks(stripes, row, sign, goal):
    """Use observed one-yard marks, excluding any inside the end zone."""
    x = grid._cross(stripes, row)[:, 0]
    points = row[2]
    i = np.clip(np.searchsorted(x, points[:, 0])-1, 0, len(x)-2)
    yards = goal + min(0, sign*10) + np.rint(5*(i+(points[:, 0]-x[i])/(x[i+1]-x[i])))
    mask = ((yards-goal)*sign > 0) & ((yards-goal)*sign < 15)
    return yards[mask], points[mask]


def _stripe_support(ink, camera, goal, sign, spec):
    """Check paint away from the fitted intersections. The end zone must be
    missing the stripe that would bisect it if this were a midfield crop.
    """
    h, w = ink.shape
    y = np.arange(2, spec.width-2, .15)
    support = []
    for delta in (-10, -5, 0, 5, 10):
        radius = max(2, round(w*(.009 if delta == -10 else .005)))
        u, v = np.rint(camera.to_image(np.column_stack((np.full_like(y, goal+sign*delta), y)))).T
        visible = (u >= radius) & (u < w-radius) & (v >= 0) & (v < h)
        if visible.sum() < 35:
            return
        xs = u[visible].astype(int)[:, None] + np.arange(-radius, radius+1)
        hit = ink[v[visible].astype(int)[:, None], xs].any(axis=1)
        support.append(round(float(hit.mean()), 3))
    if support[0] > .35 and support[1] < .2 and min(support[2:]) >= .5:
        return support


def _fit(image, stripes, level=None):
    import cv2
    from .vision import AutoRegistration, paint_alignment, sanity_problems

    if len(stripes) != 3:
        return
    h, w = image.shape[:2]
    ink = grid._markings(image, boundary=True)
    backs = list(_back_lines(stripes, ink))
    if not backs:
        return
    rows = grid._supported(stripes, grid._ticks(grid._markings(image), oblique=True, partial=True),
                           h, w, partial=True)
    if len(rows) < 2:
        return
    sides = _sidelines(image)
    options = []
    for sign, lines in backs:
        goal = NCAA.goal_a if sign == 1 else NCAA.goal_b
        for far, near in combinations(rows, 2):
            if abs(far[0]-near[0]) > .08:
                continue
            marks = [_yard_marks(stripes, row, sign, goal) for row in (far, near)]
            counts = [len(yards) for yards, _ in marks]
            if min(counts) < 4 or sum(counts) < 12:
                continue
            for side in sides:
                gap = (far[0]-side[0])*w/2 + far[1]-side[1]
                if not .14*h < gap < .6*h or abs(side[0]-far[0]) > .05:
                    continue
                corners = grid._cross(lines, side)
                if not (0 <= corners[0, 0] < w and 0 <= corners[0, 1] < h):
                    continue
                pixels = np.vstack([corners, marks[0][1], marks[1][1]])
                for name, spec in (("college", NCAA), ("nfl", NFL), ("high_school", HIGH_SCHOOL)):
                    if level and name != level:
                        continue
                    world = [(goal+sign*d, spec.width) for d in (-10, 0, 5, 10)]
                    # Hash strokes extend two feet toward the nearer sideline.
                    inset = spec.hash_inset - 1/3
                    for y, (yards, _) in zip((spec.width-inset, inset), marks):
                        world.extend((x, y) for x in yards)
                    world = np.asarray(world)
                    matrix, _ = cv2.findHomography(world, pixels, 0)
                    if matrix is None:
                        continue
                    camera = Homography(matrix)
                    errors = np.linalg.norm(camera.to_image(world)-pixels, axis=1)
                    if not np.isfinite(errors).all() or errors.max() > .008*w or errors.mean() > .004*w:
                        continue
                    pairs = list(zip(world.tolist(), pixels.tolist()))
                    if sanity_problems(camera, (w, h), spec, pairs):
                        continue
                    support = _stripe_support(ink, camera, goal, sign, spec)
                    if not support:
                        continue
                    paint = paint_alignment(image, camera, spec)
                    turf = grid._interior_turf(image, camera, spec)
                    if not np.isfinite(paint) or paint < 1.6 or turf < .75:
                        continue
                    result = AutoRegistration(homography=camera, spec=spec, correspondences=pairs,
                                              reading=SimpleNamespace(level=name), verdict="good",
                                              paint=paint, turf=turf, notes=["end-zone corner and hash rows"])
                    result.evidence = dict(method="end-zone corner", numbers=[], hashCounts=counts,
                                           stripeCount=4, goalEdge=goal, stripeSupport=support,
                                           meanErrorPixels=round(float(errors.mean()), 3))
                    options.append((errors.mean(), result))
    if len({(r.spec, r.evidence["goalEdge"]) for _, r in options}) == 1:
        return min(options, key=lambda entry: entry[0])[1]


def confirm_corner(frames, boxes, order, corners, fps, level, log):
    """Require independent fits in two frames and agreement after camera motion."""
    from .paint_auto import image_registration

    for i, stripes in corners:
        j = i + max(1, round(.2*fps))
        if j >= len(order):
            continue
        a, b = order[i], order[j]
        image = frames[a]
        first = _fit(image, stripes, level)
        if first is None:
            continue
        current = frames[b]
        second = _fit(current, grid.grid(current)[0], level)
        if second is None or second.spec != first.spec or second.evidence["goalEdge"] != first.evidence["goalEdge"]:
            continue
        motion = image_registration(current, image, boxes.get(b, []), boxes.get(a, []))
        if motion is None:
            continue
        world, pixels = map(np.asarray, zip(*second.correspondences))
        projected = first.homography.to_field(transform(motion, pixels))
        errors = np.linalg.norm(projected-world, axis=1)
        if not np.isfinite(errors).all() or np.median(errors) > .5 or errors.max() > 1.25:
            continue
        first.frame = a
        first.evidence.update(referenceSourceFrame=a, confirmingSourceFrame=b,
                              confirmationMedianYards=round(float(np.median(errors)), 3))
        log(f"    end-zone corner at frame {a} confirmed at frame {b}")
        return first
