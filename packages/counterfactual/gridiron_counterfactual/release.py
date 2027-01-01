"""Throw-time inference on normalized Hindsight tracking with the 2025 model.

The existing retrospective review uses recorded arrival data. This adapter
instead takes an explicit flight-time scenario and a caller-selected read.
Never pass post-release observations to forecast_samples.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from threading import Lock

import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

try:
    import decision_engine as engine
except ModuleNotFoundError as exc:
    if exc.name != "decision_engine":
        raise
    # An editable install exposes the package but may omit its sibling script.
    from .review import decision_engine

    engine = decision_engine()

MODEL = Path(__file__).resolve().parents[1] / "models" / "forecast_2025.joblib"
ROUTE_POSITIONS = {"WR", "TE", "RB", "FB"}
_predict_lock = Lock()


@lru_cache(maxsize=1)
def _bundle():
    # Only load the repository's own model. A request cannot supply a pickle.
    try:
        bundle = joblib.load(MODEL)
        if bundle["feature_columns"] != engine.FORECAST_FEATURES:
            raise ValueError("Unexpected release model features")
        if set(bundle["models"]) != {"tx", "ty"} or not bundle["training_games"]:
            raise ValueError("Incomplete release model")
    except Exception as exc:
        raise RuntimeError("Could not load the pass forecasting model") from exc
    return bundle


def project(play: dict, horizon: int, target: int | None) -> dict:
    """Validated release window ending on the throw, with no observed outcome."""
    ids = {"gameId": play["gameId"], "playId": play["playId"]}
    roster = {p["nflId"]: p for p in play["players"]}
    for p in roster.values():
        group = engine.POSITION_GROUPS.get(p["position"])
        if group is None or (group < 5) != (p["side"] == "offense"):
            raise ValueError("Provide a supported football position matching each player's side.")
    route_ids = {p["nflId"] for p in roster.values() if p["position"] in ROUTE_POSITIONS}
    if not route_ids:
        raise ValueError("The offense must include at least one WR, TE, RB or FB.")
    if target is not None and target not in route_ids:
        raise ValueError("Select a WR, TE, RB or FB from the offense as the hypothetical target.")
    throw = play["frames"][-1]["frameId"]
    rows = []
    previous = {p["nflId"]: p["s"] for p in play["frames"][-2]["players"]}
    for frame in play["frames"]:
        if throw - frame["frameId"] not in (0, *engine.HISTORY_FRAMES):
            continue
        for sample in frame["players"]:
            player = roster[sample["nflId"]]
            # The original Hindsight exporter drops acceleration. Match
            # gridiron_tracking.hindsight's backward speed difference at release.
            rows.append({
                **ids, **sample, "frameId": frame["frameId"], "club": player["club"],
                "jerseyNumber": player["jerseyNumber"], "displayName": player["name"],
                "playDirection": "right",
                "a": abs(sample["s"] - previous[sample["nflId"]]) * 10 if frame["frameId"] == throw else np.nan,
            })
    plays = pd.DataFrame([{
        **ids, "possessionTeam": play["possessionTeam"], "down": play["down"],
        "yardsToGo": play["yardsToGo"], "absoluteYardlineNumber": play["lineOfScrimmage"],
    }])
    data = {
        "tracking": pd.DataFrame(rows),
        "players": pd.DataFrame(roster.values()),
        "plays": plays,
        "games": pd.DataFrame([{"gameId": play["gameId"], "week": None}]),
        "player_play": pd.DataFrame([{
            **ids, "nflId": p["nflId"],
            "wasRunningRoute": int(p["nflId"] in route_ids),
            "wasTargettedReceiver": 0,
        } for p in roster.values()]),
    }
    window = pd.DataFrame([{**ids, "throw": throw, "arrival": throw + horizon, "h": horizon}])
    samples = engine.forecast_samples(data, window)
    if len(samples) != 22 or not np.isfinite(samples[engine.FORECAST_FEATURES].to_numpy()).all():
        raise ValueError("The release features are incomplete.")
    # Two small tree ensembles on just 22 rows. Avoid spinning up one worker
    # per CPU core for each request and restore the pool before returning.
    with _predict_lock:
        bundle = _bundle()
        with threadpool_limits(limits=1, user_api="openmp"):
            samples["px"], samples["py"] = engine.predict_forecast(bundle, samples)
    if not np.isfinite(samples[["px", "py"]].to_numpy()).all():
        raise RuntimeError("Non-finite model output")

    samples["in_bounds"] = samples.px.between(0, engine.FIELD_LENGTH) & samples.py.between(0, engine.FIELD_WIDTH)
    defense = samples[samples.offense == 0]
    routes = samples[samples.route == 1].copy()
    routes["separation"] = engine._separation(
        routes.px.to_numpy(), routes.py.to_numpy(), defense.px.to_numpy(), defense.py.to_numpy()
    )
    receivers = [{
        "nflId": row.nflId, "name": row.displayName, "jerseyNumber": row.jerseyNumber,
        "position": row.position, "x": round(row.px, 3), "y": round(row.py, 3),
        "separationYards": round(row.separation, 2), "inBounds": row.in_bounds,
        "eligible": bool(row.in_bounds and row.px >= row.los),
    } for row in routes.sort_values(["separation", "nflId"], ascending=[False, True]).itertuples()]
    review = None
    if target is not None:
        if target not in set(routes.loc[routes.in_bounds, "nflId"]):
            raise ValueError("The selected receiver projects out of bounds. Shorten the horizon or choose another receiver.")
        # Hypothetical choice applied ONLY after inference. The engine's
        # retrospective actuals are absent and its heuristic probabilities
        # and retrospective wording must not be exposed as model output.
        samples["target"] = (samples.nflId == target).astype(int)
        samples.loc[~samples.in_bounds, "route"] = 0
        report = engine.review_passes(samples, plays)[0]
        evidence = report["evidence"]
        other = evidence["best_alternative_receiver_id"]
        gain = evidence["alternative_separation_advantage_yards"]
        if report["decision"] == "consider_alternative":
            reason = f"{roster[other]['name']} projects {gain:.2f} yards more open than this selection."
        elif report["decision"] == "target_was_reasonable":
            reason = "No downfield alternative clears the projected separation advantage threshold."
        else:
            reason = "The selected receiver and downfield alternatives all project below the open threshold."
        review = {
            "decision": report["decision"], "reason": reason, "targetNflId": target,
            "alternativeNflId": other, "advantageYards": gain,
            "openThresholdYards": evidence["open_threshold_yards"],
            "advantageThresholdYards": evidence["advantage_threshold_yards"],
        }
    training_game = ids["gameId"] in bundle["training_games"]
    notes = [
        "Projected nearest-defender distance at the selected time. This does not estimate completion probability or play value.",
        "WR, TE, RB and FB positions stand in for route participation. Alternatives must project at or beyond the line of scrimmage.",
        "Acceleration is estimated from the last two speed samples. The actual flight time, landing point and target are excluded.",
    ]
    if training_game:
        notes.insert(0, "The model trained on this game. This is an in-sample demonstration.")
    if not samples.in_bounds.all():
        notes.append("Some positions project out of bounds. Those receivers are excluded from the decision. Try a shorter horizon.")
    if target is not None:
        notes.append("The selected receiver is hypothetical. The decision applies separation rules to the forecast.")
    return {
        "playId": f"{ids['gameId']}_{ids['playId']}", "model": MODEL.name, "simulated": True,
        "trainingGame": training_game, "snapFrameId": play["snapFrameId"], "throwFrameId": throw,
        "horizonFrames": horizon, "horizonSeconds": horizon / 10,
        "players": [{"nflId": r.nflId, "x": round(r.px, 3), "y": round(r.py, 3)}
                    for r in samples.sort_values("nflId").itertuples()],
        "receivers": receivers, "review": review, "notes": notes,
    }
