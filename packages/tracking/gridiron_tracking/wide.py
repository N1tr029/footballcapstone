"""Opt-in football-wide camera helpers. All votes come from observed bodies."""
from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .detect.color import torso_color


def suppress_nested(boxes):
    """Suppress duplicate crops of one player, including body-plus-shadow boxes.

    IoU alone misses a box covering both a player and a long shadow, or a
    vertically merged pile. Require actual containment, and keep adjacent
    bodies with different footpoints even if their shoulders overlap.
    """
    if len(boxes) < 2:
        return boxes
    scale = np.median([b.height for b in boxes])
    keep = []
    candidates = []
    for large in boxes:
        for small in boxes:
            if small is large or small.height < .6 * scale:
                continue
            shadow = large.width >= 1.65 * small.width and large.height >= 1.2 * small.height
            merged = (large.height >= 1.5 * small.height and large.height > 1.2 * scale
                      and abs(large.center[0] - small.center[0]) < .45 * small.width)
            if not (shadow or merged):
                continue
            w = max(0, min(large.x2, small.x2) - max(large.x1, small.x1))
            h = max(0, min(large.y2, small.y2) - max(large.y1, small.y1))
            if w * h >= .85 * small.width * small.height:
                break
        else:
            candidates.append(large)

    # Tile passes may agree on one helmet but disagree on the partly
    # hidden legs. Favor the higher-confidence box, retaining neighbors
    # with distinct heads even if the torso rectangles overlap.
    for box in sorted(candidates, key=lambda b: -b.score):
        if not any(abs(d.center[0] - box.center[0]) < .42 * min(d.width, box.width)
                   and abs(d.y1 - box.y1) < .18 * min(d.height, box.height)
                   for d in keep):
            keep.append(box)
    return keep


def _striped(image, box):
    """Withhold a jersey vote for repeated high-contrast monochrome stripes."""
    x, _ = box.center
    left, right = max(0, int(x - .34 * box.width)), int(x + .34 * box.width)
    top, bottom = max(0, int(box.y1 + .22 * box.height)), int(box.y1 + .49 * box.height)
    region = image[top:bottom, left:right]
    if region.shape[0] < 5 or region.shape[1] < 10:
        return False
    if (np.ptp(region, axis=2) < 40).mean() < .7:
        return False
    columns = np.median(region, axis=(0, 2))
    bands = (columns > 165).astype(int) - (columns < 85).astype(int)
    return np.count_nonzero(np.diff(bands[bands != 0])) >= 4


def label_kits(frames, boxes):
    """Use only unambiguous torso colors as evidence during association."""
    samples = []
    for index, detections in boxes.items():
        image = frames[index]
        for d in detections:
            d.team = None
            if _striped(image, d):
                continue
            color = torso_color(image, d)
            if color is not None:
                samples.append((d, color))
    if len(samples) < 12:
        return 0.
    colors = np.asarray([color for _, color in samples], dtype=float)
    # Deterministic two-median fit. Start on the axis with the largest
    # interquantile range so isolated bright markings cannot seed a side.
    bounds = np.quantile(colors, [.2, .8], axis=0)
    axis = int(np.argmax(bounds[1] - bounds[0]))
    order = np.argsort(colors[:, axis])
    centers = colors[order[[len(order) // 5, len(order) * 4 // 5]]]
    for _ in range(12):
        distances = np.linalg.norm(colors[:, None] - centers[None, :], axis=2)
        group = distances.argmin(axis=1)
        if min(np.sum(group == 0), np.sum(group == 1)) < max(6, len(samples) * .13):
            return 0.
        updated = np.array([np.median(colors[group == j], axis=0) for j in (0, 1)])
        if np.allclose(centers, updated):
            break
        centers = updated
    separation = float(np.linalg.norm(centers[0] - centers[1]))
    distances = np.linalg.norm(colors[:, None] - centers[None, :], axis=2)
    if separation < max(35., 3. * np.median(distances.min(axis=1))):
        return 0.
    for (box, _), d in zip(samples, distances):
        if min(d) < min(.45 * separation, 50) and min(d) < .65 * max(d):
            box.team = ("teamA", "teamB")[int(d.argmin())]
    return separation


def apply_groups(track, report, boxes, separation):
    """Pool exclusive jersey observations and leave ambiguous tracks unknown.

    Cap simultaneous jersey assignments, not roster size. A player entering
    the camera after another leaves can have a new ID. No identities are
    merged on the basis of jersey color.
    """
    votes = {pid: Counter() for pid in track.roster}
    times = {pid: [] for pid in track.roster}
    for check in report.frames:
        for pid, index in check.matched_boxes.items():
            times[pid].append(check.frame_index)
            votes[pid][boxes[check.frame_index][index].team] += 1
    candidates = []
    for pid, record in track.roster.items():
        record.team = "unknown"
        counts = votes[pid]
        a, b = counts["teamA"], counts["teamB"]
        n = max(a, b)
        if n < 3 or n < .7 * (a + b) or n < .45 * len(times[pid]):
            continue
        team = "teamA" if a > b else "teamB"
        candidates.append((n - min(a, b), n, pid, team))

    simultaneous = defaultdict(list)
    for margin, n, pid, team in candidates:
        for index in times[pid]:
            simultaneous[team, index].append(((margin, n), pid))
    ambiguous = set()
    for group in simultaneous.values():
        if len(group) > 11:
            # If the twelfth and eleventh have equal support, withhold
            # both. ID order is not evidence for choosing either player.
            cutoff = sorted(group, reverse=True)[11][0]
            ambiguous.update(pid for score, pid in group if score <= cutoff)

    accepted = {pid: team for _, _, pid, team in candidates if pid not in ambiguous}
    occupancy = {"teamA": Counter(), "teamB": Counter()}
    for pid, team in accepted.items():
        occupancy[team].update(times[pid])
    # A lone diverging color may simply be an official or a trainer.
    if any(max(count.values(), default=0) < 2 for count in occupancy.values()):
        return 0.
    for pid, team in accepted.items():
        track.roster[pid].team = team
    return separation
