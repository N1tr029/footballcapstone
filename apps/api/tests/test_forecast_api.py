"""Release-only inference on the committed pass, with optional ML dependencies."""
import json
import math
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.forecast import forecast_router
from api.store import PLAYS_DIR_CANDIDATES, PlayStore


PLAY = "2022090800_1030"
URL = f"/plays/{PLAY}/forecast"


@pytest.fixture(scope="module")
def store():
    directory = next((d for d in PLAYS_DIR_CANDIDATES if (d / f"{PLAY}.json").is_file()), None)
    if directory is None:
        pytest.skip("Hindsight demo pass is not installed")
    return PlayStore(str(directory))


@pytest.fixture(scope="module")
def client(store):
    app = FastAPI()
    app.include_router(forecast_router(store))
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def model():
    for package in ("joblib", "pandas", "sklearn"):
        pytest.importorskip(package)
    from gridiron_counterfactual import release
    return release


@pytest.fixture
def play(store):
    doc = json.loads(store.play_path(PLAY).read_text(encoding="utf-8"))
    doc["frames"] = [f for f in doc["frames"] if 186 <= f["frameId"] <= 207]
    return doc


def test_bundled_pass_projects_every_player(client, model, play):
    response = client.get(URL)
    assert response.status_code == 200
    result = response.json()
    assert result["playId"] == PLAY
    assert result["model"] == model.MODEL.name
    assert result["trainingGame"] is True and "in-sample" in result["notes"][0]
    assert result["simulated"] is True and result["review"] is None
    assert result["snapFrameId"] == 186 and result["throwFrameId"] == 207
    assert result["horizonSeconds"] == 1 and result["horizonFrames"] == 10
    projected = {p["nflId"]: (p["x"], p["y"]) for p in result["players"]}
    assert len(projected) == 22
    defenders = [projected[p["nflId"]] for p in play["players"] if p["side"] == "defense"]
    receivers = result["receivers"]
    assert len(receivers) == 5
    assert receivers == sorted(receivers, key=lambda r: -r["separationYards"])
    for receiver in receivers:
        point = projected[receiver["nflId"]]
        assert point == (receiver["x"], receiver["y"])
        nearest = min(math.dist(point, d) for d in defenders)
        assert receiver["separationYards"] == pytest.approx(nearest, abs=0.007)
        assert receiver["eligible"] == (point[0] >= play["lineOfScrimmage"])


def test_no_target_outcome_or_observed_arrival_in_features(client, model, play, monkeypatch):
    reference = client.get(URL, params={"horizonFrames": 13}).json()
    seen = []
    predict = model.engine.predict_forecast

    def collect(bundle, samples):
        seen.append(samples.copy())
        return predict(bundle, samples)

    monkeypatch.setattr(model.engine, "predict_forecast", collect)
    play.update(description="unrelated outcome", passResult="I", yardsGained=-30, targetNflId=1)
    play["players"][0].update(wasRunningRoute=0, wasTargettedReceiver=1)
    play["frames"].extend([{"event": "pass_arrived", "frameId": 208}, None])
    result = client.post("/forecast?horizonFrames=13", json=play).json()
    assert result == reference
    assert len(seen) == 1
    samples = seen[0]
    assert samples.target.eq(0).all()
    assert samples.h.eq(13).all() and samples.arrival.eq(220).all()
    assert samples[["x_arr", "y_arr", "tx", "ty"]].isna().all().all()
    row = samples.iloc[0]
    points = {f["frameId"]: next(s for s in f["players"] if s["nflId"] == row.nflId)
              for f in play["frames"][:-2]}
    assert row.a == pytest.approx(abs(points[207]["s"] - points[206]["s"]) * 10)
    assert row.dx5 == pytest.approx(points[207]["x"] - points[202]["x"])
    assert row.dy10 == pytest.approx(points[207]["y"] - points[197]["y"])


def test_target_choice_only_changes_review(client, model, play):
    original = client.post("/forecast", json=play).json()
    result = client.post("/forecast?targetNflId=47879", json=play).json()
    assert result["players"] == original["players"]
    assert result["receivers"] == original["receivers"]
    review = result["review"]
    assert review["decision"] == "consider_alternative"
    assert review["targetNflId"] == 47879
    assert review["alternativeNflId"] == original["receivers"][0]["nflId"]
    assert review["advantageYards"] >= model.engine.ALTERNATIVE_ADVANTAGE_YARDS
    assert "probabilities" not in review
    assert client.post("/forecast?targetNflId=0", json=play).status_code == 422
    assert client.post("/forecast?horizonFrames=5", json=play).json()["players"] != original["players"]


def test_estimated_positions_are_disclosed(client, model, play):
    play["gameId"] = 987654321
    play["provenance"] = {"coordinates": {"source": "vision", "measured": False}}
    play["frames"][-1]["players"][0]["oSource"] = "estimated"
    result = client.post("/forecast", json=play).json()
    assert result["trainingGame"] is False
    assert any("estimated from video" in note for note in result["notes"])
    assert any("orientations" in note for note in result["notes"])


def test_off_field_prediction_is_visible_but_never_recommended(client, model):
    url = "/plays/2022090800_1563/forecast?horizonFrames=20"
    result = client.get(url + "&targetNflId=44985").json()
    widest = result["receivers"][0]
    assert widest["y"] > model.engine.FIELD_WIDTH
    assert not widest["inBounds"] and not widest["eligible"]
    assert result["review"]["alternativeNflId"] != widest["nflId"]
    response = client.get(url, params={"horizonFrames": 20, "targetNflId": widest["nflId"]})
    assert response.status_code == 422 and "out of bounds" in response.json()["detail"]


def test_mislabeled_position_is_not_a_route(client, model, play):
    play["players"][0]["position"] = "CB"
    assert client.post("/forecast", json=play).status_code == 422


@pytest.mark.parametrize("update", [
    {"frameRate": 25}, {"snapFrameId": 185}, {"defensiveTeam": "BUF"},
    {"down": 0}, {"yardsToGo": None}, {"lineOfScrimmage": 65}, {"playDirection": "left"},
    {"simulated": True}, {"simulatedFrom": 1030}, {"provenance": None},
    {"provenance": {"coordinates": {"source": "simulated"}}},
    {"provenance": {"contract_valid": False}},
])
def test_invalid_context_is_not_scored(client, play, update):
    response = client.post("/forecast", json={**play, **update})
    assert response.status_code == 422 and isinstance(response.json()["detail"], str)


@pytest.mark.parametrize("damage", [
    lambda doc: doc["frames"][0].update(event=None),
    lambda doc: doc["frames"][-1].pop("ball"),
    lambda doc: doc["frames"][-1]["ball"].update(x=1),
    lambda doc: doc["frames"].pop(-3),
    lambda doc: doc["frames"][-2]["players"].pop(),
    lambda doc: doc["frames"][-1]["players"][0].update(nflId=0),
    lambda doc: doc["frames"][-1]["players"][0].update(x=119),
    lambda doc: doc["frames"][-1]["players"][0].pop("dir"),
    lambda doc: doc["players"][0].update(side="defense"),
])
def test_unreliable_tracking_is_not_scored(client, play, damage):
    damage(play)
    assert client.post("/forecast", json=play).status_code == 422


def test_unknown_play_nonpass_and_bad_horizons(client):
    assert client.get("/plays/404_404/forecast").status_code == 404
    assert client.get("/plays/2022090800_101/forecast").status_code == 422
    for horizon in (0, 31):
        assert client.get(URL, params={"horizonFrames": horizon}).status_code == 422


def test_api_still_runs_without_ml_dependencies(client, monkeypatch):
    monkeypatch.setitem(sys.modules, "gridiron_counterfactual.release", None)
    assert client.get(URL).status_code == 503
    assert client.get("/plays/2022090800_101/forecast").status_code == 422
