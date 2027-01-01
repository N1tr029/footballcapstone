"""Reconnect a player's track after a gap in visibility.

After all frames are available, compare motion on both sides of each gap.
Require a unique predecessor and successor, compatible kits, realistic travel
and strictly disjoint time spans. Ambiguous fragments keep separate IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .contract import PlayTrack
from .track import MAX_ACCEL_YPS2, MAX_SPEED_YPS


@dataclass
class StitchReport:
    merged: int = 0
    before: int = 0
    after: int = 0
    joins: list[tuple[str, str, float, float]] = field(default_factory=list)
    """Each record gives the kept ID, absorbed ID, gap in seconds and worst miss in yards."""

    def summary(self) -> str:
        return (f"stitched {self.before} tracks into {self.after} "
                f"({self.merged} join{'' if self.merged == 1 else 's'})")


def _series(track: PlayTrack, pid: str):
    ts, xy = [], []
    for f in track.frames:
        p = f.players.get(pid)
        if p is not None:
            ts.append(f.t)
            xy.append((p.x, p.y))
    return np.array(ts), np.array(xy)


def _motion_fit(times, positions, gap, displacement, gate_yards, max_speed):
    """Compare travel over a gap to the velocity at one end, in either direction."""
    start = max(0, len(times) - 4)
    duration = abs(times[-1] - times[start])
    if not duration:
        return None
    velocity = (positions[-1] - positions[start]) / duration
    speed = np.linalg.norm(velocity)
    if speed > max_speed:
        velocity *= max_speed / speed
    miss = float(np.linalg.norm(displacement - velocity * gap))
    # Velocity averages the last 'duration' seconds. Integrating bounded
    # acceleration from that midpoint gives this error budget. Allow another
    # yard for uncertainty in the two measured endpoints.
    tolerance = 1. + .5 * MAX_ACCEL_YPS2 * gap * (gap + duration)
    return miss if miss <= min(gate_yards, tolerance) else None


def stitch(
    track: PlayTrack,
    max_gap_s: float = 1.2,
    gate_yards: float = 3.5,
    max_speed: float = MAX_SPEED_YPS,
) -> StitchReport:
    """Mutate ``track`` and return the accepted joins.

    ``gate_yards`` limits prediction error at either end of the gap.
    ``max_speed`` limits the travel required to bridge it in yards per second.
    """
    rep = StitchReport()
    ids = list(track.roster)
    rep.before = len(ids)
    if len(ids) < 2:
        rep.after = rep.before
        return rep

    span = {}
    for pid in ids:
        ts, xy = _series(track, pid)
        if len(ts) >= 2:
            span[pid] = (ts, xy)
    order = sorted(span, key=lambda p: span[p][0][0])

    def conflict(a, b):
        first, second = track.roster[a].team, track.roster[b].team
        return first and second and "unknown" not in (first, second) and first != second

    # Establish candidate links before changing any identities. In a pile, a
    # match with an equally plausible alternative at either end is ambiguous.
    incoming = {p: [] for p in order}
    outgoing = {p: [] for p in order}

    for bi, b in enumerate(order):
        tb, xb = span[b]
        for a in order[:bi]:
            ta, xa = span[a]
            gap = float(tb[0] - ta[-1])
            if not (0 < gap <= max_gap_s) or conflict(a, b):
                continue
            travel = xb[0] - xa[-1]
            if np.linalg.norm(travel) > max_speed * gap:
                continue
            forward = _motion_fit(ta, xa, gap, travel, gate_yards, max_speed)
            backward = _motion_fit(tb[::-1], xb[::-1], gap, -travel, gate_yards, max_speed)
            if forward is not None and backward is not None:
                incoming[b].append((a, gap, max(forward, backward)))
                outgoing[a].append(b)

    alias = {}
    for b in order:
        if len(incoming[b]) != 1:
            continue
        a, gap, miss = incoming[b][0]
        keep = alias.get(a, a)
        if len(outgoing[a]) != 1 or conflict(keep, b):
            continue
        if track.roster[keep].team in ("unknown", None, ""):
            track.roster[keep].team = track.roster[b].team
        for f in track.frames:
            p = f.players.pop(b, None)
            if p is not None and keep not in f.players:
                f.players[keep] = p
        track.roster.pop(b, None)
        alias[b] = keep
        rep.merged += 1
        rep.joins.append((keep, b, gap, miss))

    rep.after = len(track.roster)
    return rep
