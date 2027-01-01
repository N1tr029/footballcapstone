"""Rebuild the anonymous half-second motion estimator from the bundled game.

Run python packages/counterfactual/train_motion.py to evaluate. Pass --write
to replace the small JSON model only if it beats the noisy velocity baselines.
"""

import argparse
import json
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parent
PLAYS = ROOT.parent / "replay-engine/hindsight/Assets/StreamingAssets/plays"
OUTPUT = ROOT / "gridiron_counterfactual/motion.json"
GAME_ID = 2022090800
RIDGE = .0005
NOISY_REPEATS = 4


def observed(play):
    """Only the original, normalized 10 Hz game exports or explicitly measured NGS."""
    if (play.get("gameId") != GAME_ID or play.get("frameRate") != 10
            or play.get("schemaVersion") != 1 or play.get("simulated", False) is not False
            or play.get("simulatedFrom") is not None or play.get("simulationStartFrameId") is not None
            or play.get("source", "ngs") != "ngs"):
        return False
    if "provenance" not in play:
        # Original Hindsight files predate the coordinates provenance block.
        return True
    provenance = play["provenance"]
    coords = provenance.get("coordinates") if isinstance(provenance, dict) else None
    return (isinstance(coords, dict) and coords.get("source") == "ngs"
            and coords.get("measured") is True and coords.get("simulated", False) is False)


def positions(play):
    """Use IDs only to follow a player across frames. Return time × person × XY."""
    ids = sorted(p["nflId"] for p in play["players"])
    snap = play["snapFrameId"]
    frames = [f for f in play["frames"] if f["frameId"] >= snap]
    if len(set(ids)) != 22 or len(frames) < 14 or frames[0]["event"] != "ball_snap":
        raise ValueError("Expected a complete observed play beginning at the snap")
    rows = []
    for index, frame in enumerate(frames, snap):
        players = sorted(frame["players"], key=lambda p: p["nflId"])
        if index != frame["frameId"] or [p["nflId"] for p in players] != ids:
            raise ValueError("Missing tracking frame or inconsistent player IDs")
        rows.append([(p["x"], p["y"]) for p in players])
    xy = np.asarray(rows, dtype=float)
    if not np.isfinite(xy).all():
        raise ValueError("Non-finite tracking position")
    return xy


def load_plays():
    index = json.loads((PLAYS / "index.json").read_text(encoding="utf-8"))
    games = {}
    for entry in index["plays"]:
        key = entry["gameId"], entry["playId"]
        if key[0] != GAME_ID:
            continue
        path = PLAYS / f"{key[0]}_{key[1]}.json"
        play = json.loads(path.read_text(encoding="utf-8"))
        if (play["gameId"], play["playId"]) != key or key in games:
            raise ValueError("Invalid or duplicate play in game index")
        if observed(play):
            games[key] = positions(play)
    return games


def split(plays):
    """Select every fifth whole play before generating any examples."""
    keys = sorted(plays)
    held_out = keys[4::5]
    return [k for k in keys if k not in held_out], held_out


def augment(xy, rng):
    """Moderate, correlated image-position error assumed for the stress test."""
    # Draw consistently across overlapping histories. AR(1) tracks slowly
    # wandering footpoints. The other terms model high frequency jitter and
    # a persistent per-track offset. No smoothing with subsequent samples.
    error = rng.normal(0, .18, xy.shape)
    for i in range(1, len(xy)):
        error[i] = .7 * error[i - 1] + np.sqrt(1 - .7**2) * error[i]
    return xy + error + rng.normal(0, .08, xy.shape) + rng.normal(0, .06, xy[:1].shape)


def examples(xy, rng=None):
    """Every overlapping nine-position history with a clean t+5 endpoint."""
    observed_xy = xy if rng is None else augment(xy, rng)
    windows = np.lib.stride_tricks.sliding_window_view(observed_xy[:-5], 9, axis=0)
    history = windows.transpose(0, 1, 3, 2).reshape(-1, 9, 2)
    return history, xy[13:].reshape(-1, 2) - history[:, -1]


def features(history):
    """Scalar weights modulate vectors identically on both axes."""
    steps = np.diff(history, axis=1)
    pace = np.linalg.norm(history[:, -1] - history[:, 0], axis=1) / 4
    roughness = np.sqrt((np.diff(steps, axis=1)**2).sum(axis=2).mean(axis=1)) / .4
    modifiers = np.minimum(np.stack([np.ones(len(history)), pace, roughness], axis=1), 1.)
    return (steps[:, None] * modifiers[:, :, None, None]).reshape(-1, 24, 2)


def fit(plays, train):
    gram, rhs, n = np.zeros((24, 24)), np.zeros(24), 0
    for key in train:
        for rng in (None, np.random.default_rng([17, *key])):
            history, y = examples(plays[key], rng)
            x = features(history).transpose(0, 2, 1).reshape(-1, 24)
            gram += x.T @ x
            rhs += x.T @ y.ravel()
            n += len(x)
    return np.linalg.solve(gram + RIDGE * n * np.eye(24), rhs)


def errors(history, y, weights):
    # Constant velocity from the last 0.5 s or 0.4 s. Also compare a
    # least-squares line on the last six samples, extrapolated five ticks.
    t = np.arange(6) - 2.5
    recent = history[:, -6:]
    velocity = np.einsum("n,bnd->bd", t / (t @ t), recent)
    guesses = {
        "model": np.einsum("n,bnd->bd", weights, features(history)),
        "cv_0.5s": history[:, -1] - history[:, -6],
        "cv_0.4s": (history[:, -1] - history[:, -5]) * 1.25,
        "line_0.5s": recent.mean(axis=1) + velocity * 7.5 - history[:, -1],
    }
    return {k: np.linalg.norm(prediction - y, axis=1) for k, prediction in guesses.items()}


def evaluate(plays, test, weights, noisy):
    by_play = []
    for key in test:
        trials = [errors(*examples(plays[key], np.random.default_rng([91, *key, draw]) if noisy else None),
                         weights) for draw in range(NOISY_REPEATS if noisy else 1)]
        by_play.append({k: np.concatenate([r[k] for r in trials]) for k in trials[0]})
    pooled = {k: np.concatenate([r[k] for r in by_play]) for k in by_play[0]}
    means = {k: float(v.mean()) for k, v in pooled.items()}
    return {
        "mean_error_yards": means,
        "median_error_yards": {k: float(np.median(v)) for k, v in pooled.items()},
        "model_p80_yards": float(np.quantile(pooled["model"], .80)),
        "wins_over_cv_0.5s": sum(int(r["model"].mean() < r["cv_0.5s"].mean()) for r in by_play),
    }


def build(plays):
    train, test = split(plays)
    weights = fit(plays, train)
    return {
        "version": 1, "sample_hz": 10, "history_samples": 9, "horizon_samples": 5,
        "ridge": RIDGE, "weights": weights.tolist(),
        "game_id": GAME_ID, "train_plays": len(train),
        "held_out_play_ids": [key[1] for key in test],
        "train_windows": sum((len(plays[k]) - 13) * 22 for k in train),
        "test_windows": sum((len(plays[k]) - 13) * 22 for k in test),
        "noisy_test_repeats": NOISY_REPEATS,
        "clean": evaluate(plays, test, weights, False),
        "noisy": evaluate(plays, test, weights, True),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    model = build(load_plays())
    text = json.dumps(model, indent=2, allow_nan=False) + "\n"
    print(text)
    if args.write:
        scores = model["noisy"]["mean_error_yards"]
        if scores["model"] >= min(v for k, v in scores.items() if k != "model"):
            raise SystemExit("The fitted model did not beat every noisy constant velocity baseline")
        OUTPUT.write_text(text, encoding="utf-8")
