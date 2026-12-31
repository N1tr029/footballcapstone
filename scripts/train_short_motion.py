"""Train/evaluate short movement on full plays; hold out the shipped demo game.

Run with the project's Python and the local BDB 2025 download. The raw tracking
CSV is streamed by game; no download or manual annotations are required.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from gridiron_counterfactual import motion


def games_from_csv(path):
    pending, completed = {}, set()
    for chunk in pd.read_csv(path, chunksize=200000, low_memory=False):
        last = int(chunk.gameId.iloc[-1])
        for gid, rows in chunk.groupby("gameId", sort=False):
            gid = int(gid)
            if gid in completed:
                raise ValueError("Tracking must be grouped by game to stream it safely.")
            pending.setdefault(gid, []).append(rows)
        for gid in list(pending):
            if gid != last:
                yield gid, pd.concat(pending.pop(gid), ignore_index=True)
                completed.add(gid)
    for gid, parts in pending.items():
        yield gid, pd.concat(parts, ignore_index=True)


def samples(data_dir):
    plays = pd.read_csv(data_dir / "plays.csv").set_index(["gameId", "playId"])
    positions = pd.read_csv(data_dir / "players.csv").set_index("nflId").position.to_dict()
    rng = np.random.default_rng(62)
    xs, ys, metadata = [], [], []
    for gid, rows in games_from_csv(data_dir / "tracking_week_1.csv"):
        for pid, raw in rows.groupby("playId", sort=False):
            if (gid, pid) not in plays.index:
                continue
            play = plays.loc[(gid, pid)]
            snap = raw.loc[raw.event == "ball_snap", "frameId"]
            if snap.empty or play.qbKneel or bool(play.qbSpike == True):
                continue
            snap = int(snap.min())
            stop = raw.loc[raw.event.isin(["tackle", "out_of_bounds", "touchdown", "qb_sack"]), "frameId"]
            stop = int(stop.min()) if len(stop) else int(raw.frameId.max())
            left = raw.playDirection.iloc[0] == "left"
            los = float(120 - play.absoluteYardlineNumber if left else play.absoluteYardlineNumber)
            roster = {int(r.nflId): {"side": "offense" if r.club == play.possessionTeam else "defense",
                       "position": positions.get(int(r.nflId))}
                      for r in raw[raw.nflId.notna()].drop_duplicates("nflId").itertuples()}
            frames = {}
            for fid, f in raw[raw.nflId.notna()].groupby("frameId", sort=False):
                frames[int(fid)] = {int(r.nflId): {"x": float(120-r.x if left else r.x),
                    "y": float(160/3-r.y if left else r.y), "s": float(r.s),
                    "dir": float((r.dir + (180 if left else 0)) % 360)} for r in f.itertuples()}
            cohort = "scramble" if play.passResult == "R" else "sack" if play.passResult == "S" else "run" if pd.isna(play.passResult) else "pass"
            for offset in (5, 15, 25, 35, 45):
                fid = snap + offset
                if fid not in frames or fid-5 not in frames:
                    continue
                # Mild train/input noise teaches forecasts not to amplify jitter.
                noisy = {}
                for key in (fid, fid-5):
                    noisy[key] = {nid: {**p, "x": p["x"] + rng.normal(0, .2),
                                                  "y": p["y"] + rng.normal(0, .2)}
                                  for nid, p in frames[key].items()}
                for horizon in (.5, 1., 1.5):
                    end = fid + round(horizon * 10)
                    if end > stop or end not in frames:
                        continue
                    ids, x, velocity = motion.features(noisy[fid], noisy[fid-5], roster, los,
                                                       offset/10, .5, horizon)
                    mask = [k for k, nid in enumerate(ids) if nid in frames[end]]
                    for k in mask:
                        nid = ids[k]
                        delta = np.array([frames[end][nid][a]-noisy[fid][nid][a] for a in ("x", "y")])
                        if np.linalg.norm(delta) > motion.MAX_SPEED*horizon + 1:
                            continue
                        row = x[k].copy()
                        if rng.random() < .25:
                            row[motion.FEATURES.index("position")] = -1
                        xs.append(row); ys.append(delta - velocity[k]*horizon)
                        metadata.append((gid, int(pid), cohort, horizon, *velocity[k]))
        print(f"Game {gid}: {len(xs)} player forecasts extracted", flush=True)
    return np.asarray(xs), np.asarray(ys), metadata


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, default=Path("data/bdb2025"))
    p.add_argument("--model", type=Path, default=motion.DEFAULT_MODEL)
    p.add_argument("--report", type=Path, default=Path("packages/counterfactual/reports/short_motion_evaluation.json"))
    args = p.parse_args()
    x, y, meta = samples(args.data_dir)
    games = sorted({r[0] for r in meta})
    held = sorted({2022090800, *[g for g in games if g != 2022090800][::5]})
    test = np.array([r[0] in held for r in meta]); train = ~test
    assert train.any() and test.any() and 2022090800 not in {r[0] for r, keep in zip(meta, train) if keep}
    models = [HistGradientBoostingRegressor(max_iter=180, max_leaf_nodes=20,
        min_samples_leaf=100, l2_regularization=5, random_state=62).fit(x[train], y[train, k]) for k in (0, 1)]
    predicted = np.column_stack([m.predict(x[test]) for m in models])
    errors = np.linalg.norm(predicted-y[test], axis=1); cv = np.linalg.norm(y[test], axis=1)
    cohorts = np.array([r[2] for r, keep in zip(meta, test) if keep])
    report = {"method": "short_motion_residual", "features": motion.FEATURES,
        "trainGames": sorted(set(games)-set(held)), "heldOutGames": held,
        "trainRows": int(train.sum()), "testRows": int(test.sum()),
        "inputPositionNoiseYards": .2, "horizonsSeconds": [.5, 1., 1.5],
        "cohorts": {}, "scope": "factual player positions; no defensive reaction, catch or alternative outcome model"}
    for cohort in ("all", "run", "scramble", "sack", "pass"):
        mask = np.ones(len(errors), bool) if cohort == "all" else cohorts == cohort
        if not mask.any():
            continue
        report["cohorts"][cohort] = {"rows": int(mask.sum()), "meanErrorYards": float(errors[mask].mean()),
            "constantVelocityErrorYards": float(cv[mask].mean()), "medianErrorYards": float(np.median(errors[mask])),
            "p90ErrorYards": float(np.quantile(errors[mask], .9)),
            "relativeImprovement": float(1-errors[mask].mean()/cv[mask].mean())}
    passed = all(report["cohorts"][c]["relativeImprovement"] >= .05 for c in ("all", "run", "scramble", "sack"))
    report["validated"] = bool(passed)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    if passed:
        args.model.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"models": models, **report}, args.model)
    print(json.dumps(report), flush=True)
    if not passed:
        raise SystemExit("Movement accuracy gate failed; no production model was written.")


if __name__ == "__main__":
    main()
