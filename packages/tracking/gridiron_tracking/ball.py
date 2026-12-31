"""Tracking the ball, which is the hardest object on the field.

A football is ten pixels of brown against brown-and-white players on green, occluded
for most of every running play, and a general-purpose detector reports it at around a
tenth of the confidence it gives a person. Thresholding those detections frame by frame
gives what it gave here on the first attempt: the ball on 43% of frames and blinking.

The fix is not a better threshold, it is refusing to treat frames independently. A ball
obeys physics. It cannot jump twenty yards between frames, it does not change direction
instantly while carried, and when it vanishes it is almost always behind somebody rather
than genuinely gone. So this keeps a filtered estimate and asks of each candidate "could
the ball I was tracking have got here?" — which lets a 0.07-confidence detection be
accepted when it lands where the ball was going, and a 0.3 one be rejected when it does
not.

The complete-clip path can revisit guesses using future evidence. States are
reported rather than blended, on the same principle as
``o_source``:

``detected``  a candidate was accepted this frame.
``coasted``   no candidate; the filter carried the estimate forward. Good for a fraction
              of a second, meaningless after a couple.
``carrier``   the ball is attributed to whoever possession says has it. This is not a
              sighting and must never be drawn as one.
``interpolated`` both ends support a short gap; the interior is an estimate.

A renderer that shows all three identically is lying about two of them.
"""

from __future__ import annotations

from dataclasses import dataclass, field as dc_field
from typing import Literal

import numpy as np

MAX_SPEED_YPS = 30.0
"""A thrown football leaves the hand at roughly 20 yd/s and a punt is faster. Thirty is
generous; anything above it is a detection on something that is not the ball."""

MAX_CARRY_SPEED_YPS = 11.0
"""While carried, the ball moves at running speed, not throwing speed."""

GATE_YARDS = 4.0
"""How far from the prediction a candidate may land and still be believed."""

MAX_COAST_S = 0.8
"""Past this with no sighting, the estimate is fiction and the state stops being
``coasted``."""

NEAR_PLAYER_YARDS = 5.0
"""A candidate further than this from every player, while nobody has thrown it, is
noise — grass, a helmet, a line marking."""


@dataclass
class BallSample:
    t: float
    x: float
    y: float
    source: Literal["detected", "coasted", "carrier", "interpolated", "none"]
    confidence: float = 0.0

    @property
    def measured(self) -> bool:
        return self.source == "detected"


@dataclass
class BallTrack:
    samples: list[BallSample] = dc_field(default_factory=list)
    image_observations: dict[int, dict] = dc_field(default_factory=dict)
    method: str | None = None
    consistency: dict = dc_field(default_factory=dict)

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.samples:
            out[s.source] = out.get(s.source, 0) + 1
        return out

    def at(self, t: float, tol: float = 0.06) -> BallSample | None:
        best = min(self.samples, key=lambda s: abs(s.t - t), default=None)
        return best if best and abs(best.t - t) <= tol else None

    def summary(self) -> str:
        c = self.counts()
        n = len(self.samples) or 1
        return (f"ball: {c.get('detected', 0)} detected, {c.get('coasted', 0)} coasted, "
                f"{c.get('carrier', 0)} from possession, {c.get('interpolated', 0)} interpolated, {c.get('none', 0)} unknown "
                f"({100 * c.get('detected', 0) / n:.0f}% measured)")


class BallTracker:
    """Constant-velocity filter in field yards, gated on what a ball can do.

    Deliberately simple. The value is not in the filter, it is in refusing candidates
    that imply impossible motion and in recording how each sample was arrived at.
    """

    def __init__(
        self,
        dt: float,
        gate_yards: float = GATE_YARDS,
        process_noise: float = 12.0,
        measurement_noise: float = 1.2,
    ) -> None:
        self.dt = dt
        self.gate = gate_yards
        self.x: np.ndarray | None = None
        self.P = np.eye(4) * 100.0
        self.F = np.array([[1, 0, dt, 0], [0, 1, 0, dt], [0, 0, 1, 0], [0, 0, 0, 1]], float)
        self.H = np.array([[1, 0, 0, 0], [0, 1, 0, 0]], float)
        self.R = np.eye(2) * measurement_noise ** 2
        q = process_noise ** 2
        t2, t3, t4 = dt ** 2, dt ** 3, dt ** 4
        self.Q = q * np.array([[t4 / 4, 0, t3 / 2, 0], [0, t4 / 4, 0, t3 / 2],
                               [t3 / 2, 0, t2, 0], [0, t3 / 2, 0, t2]], float)
        self.since_seen = 0.0

    def _predict(self) -> np.ndarray | None:
        if self.x is None:
            return None
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q
        v = float(np.linalg.norm(self.x[2:]))
        if v > MAX_SPEED_YPS:
            self.x[2:] *= MAX_SPEED_YPS / v
        return self.x[:2].copy()

    def _update(self, z: np.ndarray) -> None:
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K @ (z - self.H @ self.x)
        self.P = (np.eye(4) - K @ self.H) @ self.P

    def step(
        self,
        t: float,
        candidates: list[tuple[float, float, float]],
        players: np.ndarray | None = None,
        carrier_xy: tuple[float, float] | None = None,
    ) -> BallSample:
        """One frame. ``candidates`` are (x, y, confidence) in field yards."""
        pred = self._predict()

        # A candidate has to be near somebody, unless the ball is clearly in flight.
        usable = []
        for cx, cy, conf in candidates:
            if not np.isfinite([cx, cy]).all():
                continue
            if players is not None and len(players):
                d = float(np.min(np.linalg.norm(players - np.array([cx, cy]), axis=1)))
                in_flight = pred is not None and float(np.linalg.norm(self.x[2:])) > MAX_CARRY_SPEED_YPS
                if d > NEAR_PLAYER_YARDS and not in_flight:
                    continue
            usable.append((cx, cy, conf))

        pick = None
        if usable:
            if pred is None:
                pick = max(usable, key=lambda c: c[2])
            else:
                gated = [c for c in usable
                         if np.hypot(c[0] - pred[0], c[1] - pred[1]) <= self.gate]
                if gated:
                    # Nearest the prediction, not the most confident: a ball that is
                    # where it should be is the ball, whatever the detector thinks.
                    pick = min(gated, key=lambda c: np.hypot(c[0] - pred[0], c[1] - pred[1]))

        if pick is not None:
            z = np.array([pick[0], pick[1]])
            if self.x is None:
                self.x = np.array([z[0], z[1], 0.0, 0.0])
                self.P = np.diag([4.0, 4.0, MAX_SPEED_YPS ** 2, MAX_SPEED_YPS ** 2])
            else:
                self._update(z)
            self.since_seen = 0.0
            return BallSample(t, float(self.x[0]), float(self.x[1]), "detected", pick[2])

        self.since_seen += self.dt

        # Coasting extrapolates the last sighting; attribution says who is holding
        # it now. Which is better evidence depends on whether it is in the air.
        #
        # In flight nobody has it, and snapping it to the nearest pair of hands
        # would draw a thrown ball as a carried one -- so the filter coasts, which
        # is what a ball in flight actually does. Below throwing speed it is being
        # carried, and a man's measured position beats a constant-velocity guess
        # off an estimate that is already a fraction of a second old.
        #
        # This order matters now in a way it did not when attribution was only a
        # last resort: it is the source for most frames of most plays.
        in_flight = (self.x is not None
                     and float(np.linalg.norm(self.x[2:])) > MAX_CARRY_SPEED_YPS)
        coastable = self.x is not None and self.since_seen <= MAX_COAST_S

        if coastable and (in_flight or carrier_xy is None):
            return BallSample(t, float(self.x[0]), float(self.x[1]), "coasted")

        if carrier_xy is not None:
            # Possession says who has it; that is an attribution, not a sighting, and
            # the filter is re-seeded there so a later sighting can be gated sensibly.
            self.x = np.array([carrier_xy[0], carrier_xy[1], 0.0, 0.0])
            self.P = np.diag([9.0, 9.0, MAX_CARRY_SPEED_YPS ** 2, MAX_CARRY_SPEED_YPS ** 2])
            return BallSample(t, float(carrier_xy[0]), float(carrier_xy[1]), "carrier")

        return BallSample(t, float("nan"), float("nan"), "none")


def track_ball(
    times: list[float],
    candidates_by_t: dict[float, list[tuple[float, float, float]]],
    players_by_t: dict[float, np.ndarray] | None = None,
    carrier_by_t: dict[float, tuple[float, float]] | None = None,
    dt: float | None = None,
) -> BallTrack:
    """Resolve the complete clip before publishing positions.

    Unlike the streaming filter, a later coherent sequence can overturn the first
    detection or carrier guess. All alternatives remain available until selection.
    """
    evidence = []
    for t in times:
        key = round(t, 3)
        evidence.extend(BallSample(t, x, y, "detected", confidence)
                        for x, y, confidence in candidates_by_t.get(key, []))
        if key in (carrier_by_t or {}):
            x, y = carrier_by_t[key]
            evidence.append(BallSample(t, x, y, "carrier", .35))
    out = reconcile(times, evidence)
    # A detector track wholly remote from every athlete is not enough evidence.
    # A flight that starts near a player may subsequently travel through open turf.
    if players_by_t and not any(
        s.source != "none" and len(players_by_t.get(round(s.t, 3), [])) and
        np.min(np.linalg.norm(np.asarray(players_by_t[round(s.t, 3)]) - [s.x, s.y], axis=1)) <= NEAR_PLAYER_YARDS
        for s in out.samples
    ):
        out.samples = [BallSample(t, float("nan"), float("nan"), "none") for t in times]
        out.consistency["acceptedObservations"] = 0
        out.consistency["interpolatedFrames"] = 0
        out.consistency["rejectedObservations"] = [
            {"t": s.t, "x": s.x, "y": s.y, "source": s.source, "confidence": s.confidence,
             "reason": "no_player_proximity_support"}
            for s in evidence if np.isfinite([s.t, s.x, s.y, s.confidence]).all()]
    return out


def _compatible(a: BallSample, b: BallSample, max_speed: float) -> bool:
    dt = b.t - a.t
    # Consecutive carrier guesses cannot jump at throwing speed. A longer gap
    # could contain a throw, but it does not establish a flight or a new carrier.
    speed = MAX_CARRY_SPEED_YPS if a.source == b.source == "carrier" and dt <= .35 else max_speed
    return dt > 0 and np.hypot(b.x-a.x, b.y-a.y) <= speed * dt + .4


def _supported_path(evidence, max_speed, max_gap):
    """Maximum-support path through a time-ordered candidate graph, not a greedy pick."""
    if not evidence:
        return []
    scores = np.zeros(len(evidence)); previous = np.full(len(evidence), -1, dtype=int)
    for j, b in enumerate(evidence):
        reward = (2. if b.source == "detected" else 1.) + np.clip(b.confidence, 0., 1.)
        scores[j] = reward
        for i in range(j-1, -1, -1):
            a = evidence[i]; gap = b.t-a.t
            if gap > max_gap + 1e-9:
                break
            if _compatible(a, b, max_speed):
                score = scores[i] + reward - .15 * gap
                if score > scores[j]:
                    scores[j] = score; previous[j] = i
    at = int(np.argmax(scores)); path = []
    while at >= 0:
        path.append(at); at = previous[at]
    return list(reversed(path)) if len(path) >= 2 else []


def _contradicted(evidence, path):
    """Find isolated errors using stable surrounding/future motion as a check.

    A sustained turn is retained: its other points will not fit a straight local
    path. This is a conservative consistency heuristic, not a 3D physics solver.
    """
    bad = set()
    for at in path:
        point = evidence[at]
        nearby = sorted((i for i in path if i != at and abs(evidence[i].t-point.t) <= .4),
                        key=lambda i: abs(evidence[i].t-point.t))[:4]
        if len(nearby) < 3 or any(evidence[i].source != point.source for i in nearby):
            continue
        t = np.array([evidence[i].t-point.t for i in nearby])
        if np.ptp(t) < .05:
            continue
        xy = np.array([[evidence[i].x, evidence[i].y] for i in nearby])
        design = np.column_stack([t, np.ones(len(t))])
        fit = np.linalg.lstsq(design, xy, rcond=None)[0]
        residual = float(np.sqrt(np.mean(np.sum((design @ fit-xy)**2, axis=1))))
        error = float(np.linalg.norm(fit[1]-[point.x, point.y]))
        # Allow measurement noise and modest local acceleration. Don't extrapolate
        # a long distance backward from one unconfirmed later point.
        tolerance = .75 + 20 * float(np.min(np.abs(t)))**2
        if residual <= .25 and error > tolerance and error > 3*residual + .5:
            bad.add(at)
    return bad


def reconcile(times, evidence, *, max_speed=MAX_SPEED_YPS, max_gap=MAX_COAST_S,
              extrapolate=True) -> BallTrack:
    """Retrospectively select observations and rebuild only short supported gaps.

    Coordinates are never clamped toward an impossible observation. Rejected
    evidence is retained in the audit; a replacement is explicitly interpolated
    or coasted, never a sighting. Long/ambiguous gaps remain unknown.
    """
    times = list(map(float, times))
    if any(not np.isfinite(t) for t in times) or any(b <= a for a, b in zip(times, times[1:])):
        raise ValueError("ball times must be finite and strictly increasing")
    raw = list(evidence)
    ordered = sorted((s for s in raw if np.isfinite([s.t, s.x, s.y, s.confidence]).all()
                      and s.source in ("detected", "carrier")), key=lambda s: s.t)
    # Independent windows separated by a long observation gap need not be tied
    # together by an invented trajectory.
    chunks = []
    for point in ordered:
        if not chunks or point.t-chunks[-1][-1].t > max_gap + 1e-9:
            chunks.append([])
        chunks[-1].append(point)
    accepted = []; contradicted = set()
    for chunk in chunks:
        remaining = chunk[:]
        for _ in range(3):
            path = _supported_path(remaining, max_speed, max_gap)
            bad = _contradicted(remaining, path)
            if not bad:
                break
            contradicted.update(id(remaining[i]) for i in bad)
            remaining = [s for i, s in enumerate(remaining) if i not in bad]
        else:
            path = _supported_path(remaining, max_speed, max_gap)
        accepted.extend(remaining[i] for i in path)
    accepted.sort(key=lambda s: s.t)
    out = BallTrack(method="whole-clip temporal ball/carrier reconciliation"); knots = np.array([s.t for s in accepted])
    repaired = 0
    for t in times:
        at = int(np.searchsorted(knots, t))
        point = accepted[at] if at < len(accepted) else None
        if point is not None and abs(point.t-t) < 1e-7:
            out.samples.append(BallSample(t, point.x, point.y, point.source, point.confidence))
            continue
        left = accepted[at-1] if at else None
        right = point
        sample = BallSample(t, float("nan"), float("nan"), "none")
        if left is not None and right is not None and right.t-left.t <= max_gap + 1e-9:
            # Two distant carrier guesses alone do not prove an airborne pass.
            limit = MAX_CARRY_SPEED_YPS if left.source == right.source == "carrier" else max_speed
            if np.hypot(right.x-left.x, right.y-left.y) <= limit*(right.t-left.t)+.4:
                a = (t-left.t)/(right.t-left.t)
                sample = BallSample(t, left.x+(right.x-left.x)*a, left.y+(right.y-left.y)*a, "interpolated")
                repaired += 1
        elif extrapolate and left is not None and at >= 2 and t-left.t <= max_gap + 1e-9:
            previous = accepted[at-2]; gap = left.t-previous.t
            if gap <= .35 and left.source == previous.source:
                velocity = np.array([left.x-previous.x, left.y-previous.y])/gap
                limit = MAX_CARRY_SPEED_YPS if left.source == "carrier" else max_speed
                speed = np.linalg.norm(velocity)
                if speed > limit:
                    velocity *= limit/speed
                xy = np.array([left.x, left.y])+velocity*(t-left.t)
                sample = BallSample(t, float(xy[0]), float(xy[1]), "coasted")
        out.samples.append(sample)
    kept = {id(s) for s in accepted}
    rejected = [{"t": float(s.t), "x": float(s.x), "y": float(s.y), "source": s.source,
                 "confidence": float(s.confidence), "reason": "contradicted_by_surrounding_motion"
                 if id(s) in contradicted else "not_on_supported_path"}
                for s in ordered if id(s) not in kept]
    out.consistency = {"version": 1, "method": "whole-clip candidate path and retrospective motion check",
        "inputObservations": len(raw), "invalidObservations": len(raw)-len(ordered), "acceptedObservations": len(accepted),
        "rejectedObservations": rejected, "interpolatedFrames": repaired,
        "maxBallSpeedYardsPerSecond": max_speed, "maxCarrierSpeedYardsPerSecond": MAX_CARRY_SPEED_YPS,
        "positionToleranceYards": .4, "maximumGapSeconds": max_gap,
        "note": "Later evidence may overturn earlier guesses. Filled positions are estimates; unsupported gaps stay unknown."}
    return out


def revise_play(track) -> None:
    """Upgrade saved video guesses too, without rerunning detection or touching input JSON.

    Event-supported/reviewed possession paths are constructed separately from raw
    sightings. They are not independent carrier-classifier guesses.
    """
    metadata = track.meta.get("ball", {})
    if metadata.get("consistency", {}).get("version") == 1 or track.meta.get("automatic_pass") or track.meta.get("reviewed_pass"):
        return
    evidence = [BallSample(f.t, f.ball.x, f.ball.y, f.ball.source,
                           .5 if f.ball.source == "detected" else .35)
                for f in track.frames if f.ball and f.ball.source in ("detected", "carrier")]
    if not evidence:
        return
    from .contract import Ball
    result = reconcile([f.t for f in track.frames], evidence, extrapolate=False)
    original = [{"t": f.t, **f.ball.to_json()} for f in track.frames if f.ball]
    for frame, sample in zip(track.frames, result.samples):
        frame.ball = None if sample.source == "none" else Ball(sample.x, sample.y, source=sample.source)
    counts = result.counts(); n = len(track.frames) or 1
    result.consistency["originalPositions"] = original
    carriers = {str(i+1): metadata.get("carriers", {}).get(str(i+1))
                for i, frame in enumerate(track.frames) if frame.ball and frame.ball.source == "carrier"
                and str(i+1) in metadata.get("carriers", {})}
    track.meta["ball"] = {**metadata, "consistency": result.consistency, "by_source": counts,
        "carriers": carriers,
        "frames_with_a_position": n-counts.get("none", 0),
        "coverage": (n-counts.get("none", 0))/n, "measured_fraction": counts.get("detected", 0)/n,
        "raw_measured_fraction": metadata.get("raw_measured_fraction", metadata.get("measured_fraction", 0))}
