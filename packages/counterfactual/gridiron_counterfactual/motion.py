"""Anonymous player displacement at +0.5 s from nine ordered 10 Hz positions.

Pure-Python inference. See ../MOTION.md for the fit, held-out split and limits.
"""

import json
import math
from importlib.resources import files
from numbers import Real


_model = json.loads(files(__package__).joinpath("motion.json").read_text(encoding="utf-8"))
_weights = tuple(_model["weights"])
if _model["version"] != 1 or len(_weights) != 24 or not all(map(math.isfinite, _weights)):
    raise ValueError("Unsupported motion model")

# Pooled 80th percentile in a held-out synthetic-noise test, in yards.
# This is descriptive of that test, not a calibrated per-player interval.
RADIUS_YARDS = _model["noisy"]["model_p80_yards"]


def project(history) -> tuple[float, float]:
    """Return (dx, dy) in yards relative to the final observed position.

    The caller checks continuity, camera visibility and identity. Supply one
    player's chronological samples at t-0.8 through t in increments of 0.1 s.
    """
    try:
        points = [tuple(p) for p in history]
        if len(points) != 9 or any(len(p) != 2 for p in points):
            raise ValueError
        if any(isinstance(v, bool) or not isinstance(v, Real) or not math.isfinite(v)
               for p in points for v in p):
            raise ValueError
        points = [(float(x), float(y)) for x, y in points]
        steps = [(u - x, v - y) for (x, y), (u, v) in zip(points, points[1:])]
        # All scalar features are built from lengths. Applying the same weights
        # to each axis preserves orientation under rotations and reflections.
        pace = min(1., math.dist(points[-1], points[0]) / 4)
        roughness = min(1., math.sqrt(sum(math.dist(a, b)**2 for a, b in zip(steps, steps[1:])) / 7) / .4)
        weights = [_weights[i] + pace * _weights[i + 8] + roughness * _weights[i + 16] for i in range(8)]
        dx = math.fsum(w * p[0] for w, p in zip(weights, steps))
        dy = math.fsum(w * p[1] for w, p in zip(weights, steps))
        if not math.isfinite(dx) or not math.isfinite(dy):
            raise ValueError
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Expected nine finite (x, y) pairs in yards.") from exc
    return dx, dy
