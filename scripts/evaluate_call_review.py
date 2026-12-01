"""Evaluate a proposed run/pass EPA fallback without enabling it in the app.

Only down, distance, field position, quarter, clock and the proposed call enter
the estimator. Sacks and scrambles belong to the dropback action. Entire later
weeks are held out; the shipped demo game is excluded from training as well.
An accuracy check cannot establish that an observational call effect is causal.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error

FEATURES = ["down", "yardsToGo", "yards_to_goal", "quarter", "clock", "isDropback"]


def evaluate(data_dir: Path, excluded_games: list[int]) -> dict:
    plays_path, games_path = data_dir / "plays.csv", data_dir / "games.csv"
    plays = pd.read_csv(plays_path).merge(
        pd.read_csv(games_path)[["gameId", "week"]], on="gameId", validate="many_to_one")
    plays = plays[(plays.qbKneel == 0) & ~plays.qbSpike.fillna(False).astype(bool)
                  & (plays.playNullifiedByPenalty == "N") & plays.expectedPointsAdded.notna()].copy()
    plays["yards_to_goal"] = np.where(plays.yardlineSide == plays.possessionTeam,
                                      100 - plays.yardlineNumber, plays.yardlineNumber)
    plays["clock"] = plays.gameClock.str.split(":").apply(lambda z: int(z[0]) * 60 + int(z[1]))
    train = plays[(plays.week <= 7) & ~plays.gameId.isin(excluded_games)]
    test = plays[plays.week.isin([8, 9])]
    train_games, test_games = set(train.gameId), set(test.gameId)
    if train.empty or test.empty or train_games & test_games:
        raise ValueError("Training and evaluation require separate, nonempty games.")
    if train.isDropback.nunique() != 2 or test.isDropback.nunique() != 2:
        raise ValueError("Both run and dropback calls are required on both sides.")

    model = HistGradientBoostingRegressor(max_iter=150, max_leaf_nodes=10,
        min_samples_leaf=100, l2_regularization=10, random_state=17)
    model.fit(train[FEATURES], train.expectedPointsAdded)
    actual = test.expectedPointsAdded.to_numpy()
    predicted = model.predict(test[FEATURES])
    baseline = test.isDropback.map(train.groupby("isDropback").expectedPointsAdded.mean()).to_numpy()
    mse = float(mean_squared_error(actual, predicted))
    baseline_mse = float(mean_squared_error(actual, baseline))
    # Resample whole games, not individual plays from the same matchup.
    paired = pd.DataFrame({"gameId": test.gameId.to_numpy(), "n": 1,
                           "gain": (actual - baseline) ** 2 - (actual - predicted) ** 2})
    grouped = paired.groupby("gameId")[["gain", "n"]].sum().to_numpy()
    rng = np.random.default_rng(17)
    sample = grouped[rng.integers(0, len(grouped), (2000, len(grouped)))]
    draws = sample[:, :, 0].sum(axis=1) / sample[:, :, 1].sum(axis=1)
    lower, upper = [float(v) for v in np.quantile(draws, [.025, .975])]
    relative_gain = float(1 - mse / baseline_mse)
    # A deliberately modest engineering gate, not evidence of causal validity.
    passed = relative_gain >= .02 and lower > 0
    return {
        "candidate": "presnap_run_dropback_epa", "productionEnabled": False,
        "features": FEATURES, "target": "expectedPointsAdded",
        "sourceSha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in (plays_path, games_path)},
        "train": {"weeks": [1, 7], "plays": len(train),
                  "games": sorted(int(g) for g in train_games)},
        "test": {"weeks": [8, 9], "plays": len(test),
                 "games": sorted(int(g) for g in test_games)},
        "excludedTrainingGames": sorted(excluded_games),
        "baseline": "training mean EPA for each call type",
        "meanSquaredError": {"candidate": mse, "baseline": baseline_mse,
                             "relativeImprovement": relative_gain},
        "meanAbsoluteError": {"candidate": float(mean_absolute_error(actual, predicted)),
                              "baseline": float(mean_absolute_error(actual, baseline))},
        "pairedMseImprovement95Interval": [lower, upper],
        "resampling": {"unit": "game", "draws": 2000, "seed": 17},
        "minimumAccuracyGate": {"relativeMseImprovement": .02,
                                "gameBootstrapLowerBoundAboveZero": True,
                                "passed": bool(passed)},
        "limitations": ["Observational call selection is confounded by personnel, opponent and intent.",
            "This evaluates factual EPA prediction, not whether changing a call improves its outcome.",
            "No receiver, route, movement, catch or defensive response is predicted.",
            "Passing the accuracy gate alone would not authorize production deployment."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/bdb2025"))
    parser.add_argument("--exclude-game", type=int, action="append", default=[2022090800])
    parser.add_argument("--output", type=Path, default=Path("runs/demo/call-review-feasibility.json"))
    args = parser.parse_args()
    report = evaluate(args.data_dir, args.exclude_game)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"report": str(args.output), "gatePassed": report["minimumAccuracyGate"]["passed"],
                      "productionEnabled": False, **report["meanSquaredError"]}))


if __name__ == "__main__":
    main()
