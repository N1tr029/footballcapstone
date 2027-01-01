"""Exercise the video boundary without supplying a future observation."""
import json
import math
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api import video
from api.main import app
from api.movement import project_end


def _frame(i):
    return {"t": (i-6)/10, "source_frame": 3*i, "players": [
        {"id": "r", "team": "unknown", "x": 55 + i*.62, "y": 16, "u": .5, "v": .5},
    ]}


def _last(frames, last=34, missed=(), noise=.35):
    movement = {"r": {}}
    matched = {f["source_frame"]: {"r"} for f in frames if f["source_frame"] not in missed}
    project_end(frames, movement, matched, {"r"}, last, 30, noise)
    return movement["r"]["projection"]


def test_endpoint_and_model_contract():
    from gridiron_counterfactual.motion import project, RADIUS_YARDS
    frames = [_frame(i) for i in range(12)]
    result = _last(frames)
    dx, dy = project([(55+i*.62, 16) for i in range(3, 12)])
    assert result["horizon_seconds"] == .5
    assert result["source_frame"] == 33 and result["t"] == .5
    assert result["origin_x"] == 55+11*.62 and result["origin_y"] == 16
    assert result["x"] == pytest.approx(55+11*.62+dx, abs=.001)
    assert result["y"] == pytest.approx(16+dy, abs=.001)
    assert result["radius_yards"] == pytest.approx(RADIUS_YARDS, abs=.005)
    # The model sees only the final nine samples and no identity labels.
    frames[2]["players"][0]["x"] = 0
    assert _last(frames) == result


@pytest.mark.parametrize("fault", ["edge", "missing", "stale", "miss", "jitter", "camera", "jump", "short", "fit"])
def test_no_forecast_when_the_history_or_endpoint_is_unreliable(fault):
    frames = [_frame(i) for i in range(12)]
    if fault == "edge":
        for f in frames:
            f["players"][0]["x"] += 58
    if fault == "missing":
        frames[7]["players"] = []
    if fault == "camera":
        frames[9]["players"][0].pop("u")
    if fault == "jump":
        frames[8]["players"][0]["x"] += 3
    if fault == "jitter":
        for i,f in enumerate(frames):
            f["players"][0]["x"] = 50 + (i % 2)*.12
    if fault == "short":
        frames = frames[-8:]
    assert _last(frames, last=42 if fault == "stale" else 34,
                 missed=(33,) if fault == "miss" else (), noise=.7 if fault == "fit" else .35) is None


@pytest.mark.skipif(not (os.getenv("HINDSIGHT_DRILL_TRUTH") and os.getenv("HINDSIGHT_YOLOX_MODEL")),
                    reason="Requires the detector and independent motion export")
def test_forecast_from_trimmed_video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    studio = video.REPO_ROOT / "packages/replay-engine/hindsight/Studio"
    path = tmp_path / "prefix.mp4"
    src = cv2.VideoCapture(str(studio/"Drill.mp4"))
    dst = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (1280,720))
    try:
        if not dst.isOpened():
            pytest.skip("No MP4V encoder")
        for _ in range(33):
            ok, frame = src.read()
            assert ok
            dst.write(frame)
    finally:
        src.release()
        dst.release()
    with TestClient(app) as client:
        response = client.post("/analysis/video", files={"video": ("prefix.mp4",path.read_bytes(),"video/mp4")},
                               data={"calibration": (studio/"Calibration.json").read_text()})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["quality"]["decoded_frames"] == 33
    # Reference centers are read only after the truncated video has been scored.
    players = json.loads(Path(os.environ["HINDSIGHT_DRILL_TRUTH"]).read_text())

    def expected(player,t):
        return [np.interp(t,np.arange(48)/24,[f["origin"][axis]+offset for f in player["frames"]])
                for axis,offset in (("Z",59.15),("X",23.1))]

    first = data["frames"][0]
    truth = np.array([expected(p,first["t"]) for p in players])
    seen = np.array([[p["x"],p["y"]] for p in first["players"]])
    a,b = linear_sum_assignment(np.linalg.norm(seen[:,None,:]-truth[None,:,:],axis=2))
    errors = []
    for i,j in zip(a,b):
        p = data["movement"][first["players"][i]["id"]]["projection"]
        if not p:
            continue
        at = p["t"]+p["horizon_seconds"]
        assert 33/24 < at <= 47/24
        errors.append(math.dist([p["x"],p["y"]],expected(players[j],at)))
    print("Half-second projection errors on withheld drill positions (yd)",np.round(errors,3))
    assert len(errors)>=3 and np.median(errors)<1.25
