"""Exercise the upload boundary and real MP4 -> registration -> PlayTrack path."""

import json
import os
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import video

app = FastAPI()
app.include_router(video.router)
client = TestClient(app)
POINTS = [dict(u=u, v=v, x=50 + u * 10, y=21 + v * 10)
          for u, v in ((0, 0), (1, 0), (1, 1), (0, 1))]


def post(clip=b"clip", **changes):
    calibration = dict(points=POINTS, propagate=False)
    calibration.update(changes)
    return client.post("/analysis/video", files={"video": ("../upload.mov", clip, "video/quicktime")},
                       data={"calibration": json.dumps(calibration)})


def test_missing_extras_keep_router_usable(monkeypatch):
    monkeypatch.delenv("HINDSIGHT_YOLOX_MODEL", raising=False)
    assert "/analysis/video" in client.get("/openapi.json").json()["paths"]
    response = post()
    assert response.status_code == 503
    assert "requirements-video.txt" in response.text or "HINDSIGHT_YOLOX_MODEL" in response.text


@pytest.fixture
def configured(tmp_path, monkeypatch):
    pytest.importorskip("python_multipart")
    model = tmp_path / "local.onnx"
    model.touch()
    monkeypatch.setenv("HINDSIGHT_YOLOX_MODEL", str(model))
    return model


@pytest.mark.parametrize("changes", [
    dict(points=POINTS[:3]), dict(points=[dict(POINTS[0], u=float("nan")), *POINTS[1:]]),
    dict(points=[dict(POINTS[0], y=56), *POINTS[1:]]), dict(propagate="yes"), dict(snap_frame=True),
    dict(level="auto"), dict(weights="another.onnx"), dict(video="/tmp/other.mp4"),
])
def test_rejects_malformed_or_unsafe_parameters(configured, changes):
    assert post(**changes).status_code == 422


def test_form_file_and_stream_limits(configured, monkeypatch):
    assert client.post("/analysis/video", json={}).status_code == 415
    assert post(b"").status_code == 422
    monkeypatch.setattr(video, "MAX_BYTES", 10)
    assert post(b"z" * 11).status_code == 413
    assert post(b"z" * 40_000).status_code == 413


@pytest.fixture
def clip(tmp_path):
    cv2 = pytest.importorskip("cv2")
    np = pytest.importorskip("numpy")
    pytest.importorskip("scipy")
    path = tmp_path / "input.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (320, 180))
    if not writer.isOpened():
        pytest.skip("OpenCV build lacks an MP4 encoder")
    try:
        for _ in range(12):
            image = np.full((180, 320, 3), (25, 130, 35), np.uint8)
            image[35:108, 105:124] = (220, 30, 20)
            image[35:108, 133:152] = (35, 20, 220)
            writer.write(image)
    finally:
        writer.release()
    return path.read_bytes()


def test_media_calibration_and_snap_errors(configured, clip):
    assert post(b"#EXTM3U").status_code == 415
    assert post(clip, snap_frame=12).status_code == 422
    assert post(clip, points=[POINTS[0]] * 4).status_code == 422
    folded = [dict(p, x=110 - p["x"]) if p["v"] else p for p in POINTS]
    assert post(clip, points=folded).status_code == 422
    assert post(clip, points=[dict(p, v=p["u"]) for p in POINTS]).status_code == 422
    three_on_one_line = [POINTS[0], POINTS[1], dict(u=.5, v=0, x=55, y=21), POINTS[3]]
    assert post(clip, points=three_on_one_line).status_code == 422


def test_bad_model_is_a_server_error_and_temp_data_is_removed(configured, clip, monkeypatch):
    monkeypatch.setattr(video.tempfile, "tempdir", str(configured.parent))
    response = post(clip)
    assert response.status_code == 503
    assert "HINDSIGHT_YOLOX_MODEL" in response.json()["detail"]
    assert "local.onnx" not in response.text
    assert not list(configured.parent.glob("hindsight-video-*"))


def test_positions_timing_interactions_and_cleanup(configured, clip, monkeypatch):
    from gridiron_tracking import render
    from gridiron_tracking.detect import yolox
    from gridiron_tracking.registration import vision

    class LocalBoxes:
        def __init__(self, weights):
            assert Path(weights) == configured

        def boxes(self, image, *args):
            assert image.shape == (180, 320, 3)
            return [(105, 35, 124, 108, .9), (133, 35, 152, 108, .9)]

    def forbidden(*args, **kwargs):
        pytest.fail("No remote registration or rendered video expected")

    monkeypatch.setattr(yolox, "OpenCVYoloX", LocalBoxes)
    monkeypatch.setattr(vision, "auto_register", forbidden)
    monkeypatch.setattr(render.verifymod, "side_by_side", forbidden)
    monkeypatch.setattr(video.tempfile, "tempdir", str(configured.parent))
    monkeypatch.setattr(video, "MAX_PIXELS", 320 * 180 * 9)
    response = post(clip, snap_frame=3)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["provenance"]["registration"] == "pinned"
    assert data["provenance"]["snap_frame"] == 3
    assert data["provenance"]["ball_tracked"] is False
    assert data["quality"]["decoded_frames"] == 9
    assert data["quality"]["tracks"] == 2
    assert "first 9" in data["warnings"][0]
    assert data["frames"][0]["t"] == -.3
    assert data["frames"][-1]["t"] == .5
    assert [frame["source_frame"] for frame in data["frames"]] == list(range(9))
    players = data["frames"][0]["players"]
    assert {p["team"] for p in players} == {"teamA", "teamB"}
    assert min(p["x"] for p in players) == pytest.approx(50 + 114.5 / 32, abs=.002)
    assert all(p["y"] == 27 and p["speed"] == 0 for p in players)
    assert min(p["u"] for p in players) == pytest.approx(114.5 / 320, abs=.001)
    assert all(p["v"] == pytest.approx(.6, abs=.001) for p in players)
    assert data["interactions"]["inferred"]
    assert data["interactions"]["engagements"][0]["kind"] in ("block", "collision")
    assert not list(configured.parent.glob("hindsight-video-*"))
    assert "local.onnx" not in response.text and "upload.mov" not in response.text


def test_no_tracks_is_actionable(configured, clip, monkeypatch):
    from gridiron_tracking.detect import yolox

    monkeypatch.setattr(yolox.OpenCVYoloX, "__init__", lambda self, weights: None)
    monkeypatch.setattr(yolox.OpenCVYoloX, "boxes", lambda *args: [])
    response = post(clip)
    assert response.status_code == 422
    assert "stable player tracks" in response.json()["detail"]


def test_real_local_model_if_configured(clip):
    pytest.importorskip("python_multipart")
    if not os.getenv("HINDSIGHT_YOLOX_MODEL"):
        pytest.skip("Local OpenCV Zoo YOLOX-S model not configured")
    # Colored rectangles must not be presented as real player tracks.
    response = post(clip)
    assert response.status_code == 422
    assert "stable player tracks" in response.json()["detail"]


@pytest.mark.skipif(not (os.getenv("HINDSIGHT_DRILL_TRUTH") and os.getenv("HINDSIGHT_YOLOX_MODEL")),
                    reason="Set both HINDSIGHT_DRILL_TRUTH and HINDSIGHT_YOLOX_MODEL for local accuracy QA")
def test_drill_accuracy():
    """Compare the six recovered tracks with independent Drill.cs origins."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    studio = video.REPO_ROOT / "packages/replay-engine/hindsight/Studio"
    calibration = json.loads((studio / "Calibration.json").read_text())
    response = post((studio / "Drill.mp4").read_bytes(), **calibration)
    assert response.status_code == 200, response.text
    data = response.json()
    frames = data["frames"]
    assert data["quality"]["decoded_frames"] == 48
    assert len(frames) == 20 and all(len(f["players"]) == 6 for f in frames)
    assert data["quality"]["tracks"] == 6

    # Truth is read only AFTER the upload completes. In render_drill.py the
    # center in Unity (X, Z) maps to field yards (Z + 59.15, X + 23.1).
    truth = json.loads(Path(os.environ["HINDSIGHT_DRILL_TRUTH"]).read_text())
    times = np.array([frame["t"] for frame in frames])
    np.testing.assert_allclose(times, np.arange(20) / 10)
    expected = np.empty((20, 6, 2))
    for j, player in enumerate(truth):
        for axis, (key, offset) in enumerate((("Z", 59.15), ("X", 23.1))):
            path = [sample["origin"][key] + offset for sample in player["frames"]]
            expected[:, j, axis] = np.interp(times, np.arange(48) / 24, path)
    rows = [sorted(f["players"], key=lambda p: p["id"]) for f in frames]
    actual = np.array([[[p["x"], p["y"]] for p in row] for row in rows])

    # Match identities only once. Rematching at each sample would hide swaps.
    distances = np.linalg.norm(expected[:, :, None, :] - actual[:, None, :, :], axis=-1)
    assignment = linear_sum_assignment(distances[0])[1]
    for d in distances[1:]:
        np.testing.assert_array_equal(linear_sum_assignment(d)[1], assignment)
    for row in rows:
        colors = [row[i]["team"] for i in assignment]
        assert set(colors) == {"teamA", "teamB"}
        assert all((color == colors[0]) == (p["away"] == truth[0]["away"]) for p, color in zip(truth, colors))
    error = np.linalg.norm(expected - actual[:, assignment, :], axis=-1)
    print(f"Drill: {error.size} samples, mean {error.mean():.3f} yd, median {np.median(error):.3f} yd, "
          f"p95 {np.percentile(error, 95):.3f} yd, max {error.max():.3f} yd")
    assert np.median(error) < .30 and np.percentile(error, 95) < .60 and error.max() < 1
