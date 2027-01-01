"""Descriptive movement estimates from camera-covered, smoothed 10 Hz tracks."""
from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True)
class _Point:
    t: float
    frame: int
    xy: tuple[float, float]
    team: str
    matched: bool


def _continues(a: _Point, b: _Point) -> bool:
    # Reject resampled copies of a source frame, missed camera poses, player
    # dropouts and jumps above 14 yd/s. Never infer a cut across a gap.
    return (b.frame > a.frame and math.isclose(b.t - a.t, .1, abs_tol=.001)
            and math.dist(a.xy, b.xy) <= 1.4)


def _segments(points, noise):
    """Only short, bracketed detector misses within a visible track are usable."""
    segment = []
    last_hit = -1
    for i, p in enumerate(points):
        # A single footpoint displaced sideways can look like two valid
        # half-second vectors meeting at a sharp corner. If it jumps away
        # and immediately returns, split there rather than invent a new point.
        if 0 < i < len(points) - 1:
            a, b = points[i - 1], points[i + 1]
            if _continues(a, p) and _continues(p, b):
                midpoint = ((a.xy[0] + b.xy[0]) / 2, (a.xy[1] + b.xy[1]) / 2)
                if math.dist(p.xy, midpoint) > 2 * noise:
                    continue
        if segment and (not _continues(segment[-1], p) or len(segment) - last_hit > 3):
            if last_hit >= 5:
                yield segment[:last_hit + 1]
            segment, last_hit = [], -1
        if p.matched:
            last_hit = len(segment)
        if last_hit >= 0:
            segment.append(p)
    if last_hit >= 5:
        yield segment[:last_hit + 1]


def _path(points, noise):
    """Simplify within the footpoint noise scale before adding segment lengths.

    A sum of all 10 Hz hops would turn stationary jitter into running distance.
    Split each chord only where the path diverges by more than that tolerance.
    """
    a, b = points[0].xy, points[-1].xy
    d = math.dist(a, b)
    if len(points) <= 2:
        return d
    dx, dy = b[0] - a[0], b[1] - a[1]
    farthest, index = 0, 0
    for i, p in enumerate(points[1:-1], 1):
        x, y = p.xy[0] - a[0], p.xy[1] - a[1]
        u = min(1, max(0, (x * dx + y * dy) / d**2)) if d else 0
        error = math.hypot(x - u * dx, y - u * dy)
        if error > farthest:
            farthest, index = error, i
    if farthest <= noise:
        return d
    return _path(points[:index + 1], noise) + _path(points[index:], noise)


def _leg(window, noise):
    """A half-second displacement supported throughout the window."""
    if not (window[0].matched and window[-1].matched and sum(p.matched for p in window) >= 4):
        return None
    a, b = window[0].xy, window[-1].xy
    d = math.dist(a, b)
    if d < 2 * noise:
        return None
    # A single sudden jump followed or preceded by a stationary track is
    # not a sustained speed. Require forward progress in both outer 0.2 s.
    dx, dy = b[0] - a[0], b[1] - a[1]
    for start, end in ((window[0], window[2]), (window[3], window[5])):
        progress = (end.xy[0] - start.xy[0]) * dx + (end.xy[1] - start.xy[1]) * dy
        if progress < .15 * d**2:
            return None
    return dx, dy, d


def _turn(before, after, noise):
    # Each endpoint can move by a noise radius. Demand a heading change
    # larger than the combined angular uncertainty of both half-second legs.
    if not before or not after or min(before[2], after[2]) < 1.75:
        return None
    x, y, d = before
    u, v, e = after
    angle = math.degrees(math.atan2(abs(x * v - y * u), x * u + y * v))
    uncertainty = math.degrees(math.asin(2 * noise / d) + math.asin(2 * noise / e))
    return angle if angle >= 45 and angle > uncertainty else None


def _closest(visible, movement):
    """Smallest three-sample median for the same two opposing jersey tracks."""
    pairs = {}
    for index in sorted(visible):
        players = visible[index]
        for (a, p), (b, q) in combinations(players.items(), 2):
            if {p.team, q.team} == {"teamA", "teamB"}:
                pairs.setdefault((a, b), []).append((math.dist(p.xy, q.xy), p, q))
    for (a, b), observations in pairs.items():
        for i in range(2, len(observations)):
            window = observations[i - 2:i + 1]
            if not all(_continues(left[k], right[k]) for left, right in zip(window, window[1:]) for k in (1, 2)):
                continue
            # Keep the timestamp of the actual median sample, including on bends.
            distance, point, _ = sorted(window, key=lambda row: row[0])[1]
            for pid, other in ((a, b), (b, a)):
                previous = movement[pid]["closest"]
                if previous is None or distance < previous["yards"]:
                    movement[pid]["closest"] = dict(id=other, yards=distance, t=point.t, source_frame=point.frame)


def project_end(frames, movement, matched, reliable_ids, last_frame, fps, noise):
    """Extend only well-supported tracks at the end of the analyzed footage.

    Offline smoothing and association can use later observations in this clip.
    Restrict the model to the terminal window. The target must be beyond
    the last decoded frame, even if several people disappear near the end.
    """
    for record in movement.values():
        record["projection"] = None
    if len(frames) < 9 or not reliable_ids or noise > .55:
        return
    tail = frames[-9:]
    final = tail[-1]["source_frame"]
    if not 0 <= last_frame - final <= math.ceil(.1 * fps):
        return
    from gridiron_counterfactual.motion import RADIUS_YARDS, project

    for pid in reliable_ids & movement.keys():
        points = []
        for frame in tail:
            p = next((p for p in frame["players"] if p["id"] == pid), None)
            if p is None or "u" not in p or "v" not in p:
                break
            i = frame["source_frame"]
            points.append(_Point(frame["t"], i, (p["x"], p["y"]), p["team"], pid in matched.get(i, ())))
        if len(points) != 9 or sum(p.matched for p in points) < 7:
            continue
        if not any(len(segment) == 9 for segment in _segments(points, noise)):
            continue
        if not _leg(points[-6:], noise):
            continue
        dx, dy = project([p.xy for p in points])
        x, y = points[-1].xy
        if (not 0 <= x + dx <= 120 or not 0 <= y + dy <= 160 / 3
                or not noise < math.hypot(dx, dy) <= 5.5):
            continue
        movement[pid]["projection"] = dict(
            origin_x=x, origin_y=y, x=round(x+dx, 3), y=round(y+dy, 3),
            t=points[-1].t, source_frame=final, horizon_seconds=.5,
            radius_yards=round(RADIUS_YARDS, 2),
        )


def summarize_movement(frames, reliable_ids, matched, noise=.35):
    """Return one record per ID. A missing estimate is always explicit."""
    tracks = {}
    for frame in frames:
        index = frame["source_frame"]
        for player in frame["players"]:
            pid = player["id"]
            points = tracks.setdefault(pid, [])
            if pid in reliable_ids and "u" in player and "v" in player:
                points.append(_Point(frame["t"], index, (player["x"], player["y"]), player["team"],
                                     pid in matched.get(index, ())))

    movement, visible = {}, {}
    for pid, points in tracks.items():
        duration = distance = 0
        speed = speed_t = cut = None
        for segment in _segments(points, noise):
            duration += segment[-1].t - segment[0].t
            if max(math.dist(p.xy, segment[0].xy) for p in segment) >= 2 * noise:
                distance += _path(segment, noise)
            for p in segment:
                if p.matched:
                    visible.setdefault(p.frame, {})[pid] = p
            legs = [_leg(segment[i:i + 6], noise) for i in range(len(segment) - 5)]
            for i, leg in enumerate(legs):
                if leg and (speed is None or leg[2] * 2 > speed):
                    speed, speed_t = leg[2] * 2, segment[i + 5].t
                if i < 5:
                    continue
                angle = _turn(legs[i - 5], leg, noise)
                if angle and (cut is None or angle > cut["degrees"]):
                    p = segment[i]
                    cut = dict(degrees=angle, t=p.t, source_frame=p.frame)
        movement[pid] = dict(observed_seconds=round(duration, 2),
                             path_yards=round(distance, 2) if distance else None,
                             peak_speed_yps=round(speed, 2) if speed else None,
                             peak_speed_t=speed_t, cut=cut, closest=None)
    _closest(visible, movement)
    for metrics in movement.values():
        if metrics["closest"]:
            metrics["closest"]["yards"] = round(metrics["closest"]["yards"], 2)
        if metrics["cut"]:
            metrics["cut"]["degrees"] = round(metrics["cut"]["degrees"], 1)
    return movement
