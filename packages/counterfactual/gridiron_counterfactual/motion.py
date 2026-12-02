"""Short player forecasts from observed positions, including plays without throws.

These are factual movement forecasts, not a model of how a defence would react
to a changed call. No ball landing point or eventual play outcome is an input.
Coordinates use the Hindsight convention: offence attacks +x, compass bearings.
"""
from __future__ import annotations

import math
import os
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

ROOT = Path(os.environ.get("HINDSIGHT_RESOURCE_ROOT", Path(__file__).resolve().parents[3]))
DEFAULT_MODEL = ROOT / "packages/counterfactual/models/short_motion.joblib"
FEATURES = ["x_los", "y_mid", "vx", "vy", "speed", "offense", "position",
            "opp_dx", "opp_dy", "opp_distance", "own_dx", "own_dy", "own_distance",
            "t_snap", "horizon"]
POSITIONS = {"QB": 0, "RB": 1, "FB": 1, "WR": 2, "TE": 3, "C": 4, "G": 4, "T": 4,
             "OL": 4, "OT": 4, "OG": 4, "DE": 5, "DT": 5, "NT": 5,
             "LB": 6, "OLB": 6, "ILB": 6, "MLB": 6, "CB": 7, "DB": 7,
             "SS": 8, "FS": 8}
MAX_SPEED = 12.0
MAX_HORIZON = 1.5


def observed(frame):
    result = {}
    for p in frame.get("players", []):
        # The renderer may retain a smoothed estimate. Analysis needs the source
        # observation, and must never train on its own display interpolation.
        raw = p.get("originalObservation") or p
        if raw.get("observed") is False or raw.get("estimated") is True:
            continue
        if not all(math.isfinite(float(raw.get(k, math.nan))) for k in ("x", "y")):
            continue
        result[int(p["nflId"])] = {**p, **raw}
    return result


def features(now, before, roster, los, t, history_seconds, horizon):
    """One feature row per observed player. ``before`` never follows ``now``."""
    ids = sorted(pid for pid in now if pid in roster)
    xy = np.array([[now[p]["x"], now[p]["y"]] for p in ids], float)
    rows, velocities = [], []
    for i, pid in enumerate(ids):
        p, info = now[pid], roster[pid]
        if pid in before and history_seconds > .05:
            v = (xy[i] - [before[pid]["x"], before[pid]["y"]]) / history_seconds
        else:
            a = math.radians(float(p.get("dir") or 0))
            v = np.array([math.sin(a), math.cos(a)]) * float(p.get("s") or 0)
        v *= min(1., MAX_SPEED / max(float(np.linalg.norm(v)), 1e-9))
        velocities.append(v)
        same = [j for j, other in enumerate(ids) if other != pid
                and roster[other].get("side") == info.get("side")]
        opp = [j for j, other in enumerate(ids)
               if roster[other].get("side") != info.get("side")]
        def nearest(indices):
            if not indices:
                return [0., 0., 60.]
            delta = xy[indices] - xy[i]
            k = int(np.linalg.norm(delta, axis=1).argmin())
            return [*delta[k], float(np.linalg.norm(delta[k]))]
        rows.append([xy[i, 0] - los, xy[i, 1] - 160 / 6, *v,
                     float(np.linalg.norm(v)), int(info.get("side") == "offense"),
                     POSITIONS.get(str(info.get("position") or "").upper(), -1),
                     *nearest(opp), *nearest(same), float(t), float(horizon)])
    return ids, np.asarray(rows, float), np.asarray(velocities, float)


@lru_cache(maxsize=2)
def _load(path, stamp):
    bundle = joblib.load(path)
    if bundle.get("features") != FEATURES or not bundle.get("validated"):
        raise ValueError("The short movement model has not passed its held-out checks.")
    return bundle


def load(path=DEFAULT_MODEL):
    path = Path(path)
    return _load(str(path), path.stat().st_mtime_ns)


def predict(now, before, roster, los, t, history_seconds, horizon, bundle=None):
    if not 0 < horizon <= MAX_HORIZON:
        raise ValueError("Short movement forecasts are limited to 1.5 seconds.")
    bundle = load() if bundle is None else bundle
    ids, x, velocity = features(now, before, roster, los, t, history_seconds, horizon)
    if not ids:
        return {}
    residual = np.column_stack([m.predict(x) for m in bundle["models"]])
    delta = velocity * horizon + residual
    scale = np.minimum(1., MAX_SPEED * horizon / np.maximum(np.linalg.norm(delta, axis=1), 1e-9))
    delta *= scale[:, None]
    return {pid: {"x": float(np.clip(now[pid]["x"] + delta[k, 0], 0., 120.)),
                  "y": float(np.clip(now[pid]["y"] + delta[k, 1], 0., 160 / 3)),
                  "s": float(np.linalg.norm(delta[k]) / horizon),
                  "dir": float(math.degrees(math.atan2(delta[k, 0], delta[k, 1])) % 360)}
            for k, pid in enumerate(ids)}
