"""Upload-only film analysis, local field fitting and image-only recovery."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import video

cv2 = pytest.importorskip("cv2")
np = pytest.importorskip("numpy")
pytest.importorskip("scipy")
pytest.importorskip("python_multipart")
from api import auto_video

app = FastAPI()
app.include_router(video.router)
client = TestClient(app)


def upload(clip, options=None):
    fields = {"calibration": json.dumps(options)} if options is not None else {}
    return client.post("/analysis/video", files={"video": ("sample.mp4", clip, "video/mp4")}, data=fields)


@pytest.fixture
def clip(tmp_path, monkeypatch):
    from gridiron_tracking.detect import yolox
    from gridiron_tracking.registration import vision

    path = tmp_path / "clip.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 20, (320, 180))
    if not writer.isOpened():
        pytest.skip("This OpenCV build lacks an MP4 encoder")
    try:
        for i in range(24):
            image = np.full((180, 320, 3), (20, 120, 20), np.uint8)
            image[35:108, 80 + i:100 + i] = (230, 15, 30)
            image[35:108, 141:161] = (20, 20, 225)
            writer.write(image)
    finally:
        writer.release()
    weights = tmp_path / "trusted.onnx"
    weights.touch()
    monkeypatch.setenv("HINDSIGHT_YOLOX_MODEL", str(weights))

    class LocalDetections:
        def __init__(self, model):
            assert Path(model) == weights
            self.n = 0

        def boxes(self, image, *args):
            i = self.n
            self.n += 1
            found = [(141, 35, 161, 108, .95)]
            if i != 10:  # One missed observation in the moving track.
                found.append((80 + i, 35, 100 + i, 108, .9))
            return found

    monkeypatch.setattr(yolox, "OpenCVYoloX", LocalDetections)
    monkeypatch.setattr(vision, "auto_register", lambda *a, **kw: pytest.fail("remote registration"))
    return path.read_bytes()


def _estimate(samples, level):
    assert sorted(samples) == [0, 12, 23]
    return SimpleNamespace(matrix=[[32, 0, -1600], [0, 18, -378], [0, 0, 1]],
                           level=level or "nfl", frame=12, relative=True, method="field test",
                           line_count=4, rms_yards=.1, warnings=[])


def test_upload_only_without_markings_tracks_people_in_image_space(clip, monkeypatch):
    monkeypatch.setattr(auto_video, "_estimate", lambda *args: None)
    response = upload(clip)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == data["coverage"]["mode"] == "image"
    assert data["provenance"]["calibration"] == "unavailable"
    assert data["provenance"]["units"] == "normalized_image"
    assert data["quality"]["agreement"] is None
    assert data["movement"] == {} and not data["interactions"]["engagements"]
    assert data["quality"]["tracks"] == data["coverage"]["peak_verified"] == 2
    assert data["quality"]["frames"] == 12
    observed = set()
    for frame, check in zip(data["frames"], data["coverage"]["frames"], strict=True):
        assert frame["source_frame"] == check["source_frame"]
        assert len(frame["players"]) == 2
        assert check["verified"] == (1 if frame["source_frame"] == 10 else 2)
        assert len(check["unverified_ids"]) == 2 - check["verified"]
        for p in frame["players"]:
            observed.add(p["id"])
            assert p["team"] == "unknown" and set(p) == {"id", "team", "u", "v"}
            assert 0 <= p["u"] <= 1 and p["v"] == pytest.approx(.6)
    assert len(observed) == 2
    assert any("landmark" in warning for warning in data["warnings"])


def test_auto_pins_local_estimate_and_keeps_snap_time(clip, monkeypatch):
    monkeypatch.setattr(auto_video, "_estimate", _estimate)
    response = upload(clip, dict(level="college", snap_frame=4, propagate=False))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "field" and data["provenance"]["calibration"] == "auto"
    assert data["provenance"]["relative"] and data["provenance"]["anchor_frame"] == 12
    assert data["provenance"]["level"] == "college"
    assert data["frames"][0]["t"] == -.2
    assert not data["provenance"]["resampled"]
    assert data["quality"]["analysis_frames"] == 24
    assert not data["quality"]["truncated"]
    assert data["movement"] and data["coverage"]["mode"] == "standard"
    assert all(p["y"] == 27 for p in data["frames"][0]["players"])
    assert any("origin" in warning for warning in data["warnings"])


def test_failed_camera_tracking_reuses_detections(clip, monkeypatch):
    from gridiron_tracking.detect import yolox

    monkeypatch.setattr(auto_video, "_estimate", _estimate)
    detect = yolox.OpenCVYoloX.boxes
    calls = []

    def counted(*args):
        calls.append(True)
        return detect(*args)

    monkeypatch.setattr(yolox.OpenCVYoloX, "boxes", counted)
    # Flat synthetic turf contains too few points to propagate the camera.
    response = upload(clip)
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "image"
    assert len(calls) == 24


def test_poor_fit_never_reports_yards(clip, monkeypatch):
    def weak(*args):
        estimate = _estimate(*args)
        estimate.rms_yards = 3
        return estimate

    monkeypatch.setattr(auto_video, "_estimate", weak)
    response = upload(clip)
    assert response.status_code == 200 and response.json()["mode"] == "image"


def test_broken_camera_transform_still_returns_observations(clip, monkeypatch):
    from gridiron_tracking import render

    def broken(*args, **kwargs):
        raise np.linalg.LinAlgError("singular pose")

    monkeypatch.setattr(auto_video, "_estimate", _estimate)
    monkeypatch.setattr(render, "_register", broken)
    response = upload(clip)
    assert response.status_code == 200, response.text
    assert response.json()["mode"] == "image"
    assert response.json()["coverage"]["peak_verified"] == 2


@pytest.mark.parametrize("setting,extra,expected", [
    (None, 2, True), (None, 0, False), (True, 0, True), (False, 2, False),
])
def test_tiles_are_adaptive_unless_explicit(monkeypatch, setting, extra, expected):
    from gridiron_tracking.clips import ClipSpec
    from gridiron_tracking.detect import Detection

    class WideProbe:
        def __init__(self, **kw):
            assert setting is None  # Explicit choices skip the probe.
            self.tiles = 1

        def detect(self, frame, image):
            count = 5 + (extra if self.tiles == 2 else 0)
            return [Detection(frame, 20*i, 25, 20*i+15, 70, .9) for i in range(count)]

    spec = ClipSpec("fixture", "local.mp4")
    monkeypatch.setattr(auto_video, "YoloDetector", WideProbe)
    monkeypatch.setattr(auto_video, "_samples", lambda *args: {0: np.zeros((360, 640, 3), np.uint8)})
    monkeypatch.setattr(auto_video, "_estimate", lambda *args: None)
    auto_video.prepare_auto(spec, 640, 360, video.Calibration(wide=setting))
    assert spec.track.full_field is expected
    assert spec.detect.tiles == (2 if expected else 1)


def test_empty_clip_no_detections_or_invalid_settings(clip, monkeypatch):
    from gridiron_tracking.detect import yolox

    monkeypatch.setattr(auto_video, "_estimate", lambda *args: None)
    monkeypatch.setattr(yolox.OpenCVYoloX, "boxes", lambda *args: [])
    response = upload(clip)
    assert response.status_code == 422 and "stable player tracks" in response.text
    assert upload(b"").status_code == 422
    for bad in (dict(points=[]), dict(wide="yes"), dict(snap_frame=24), dict(weights="user.onnx")):
        assert upload(clip, bad).status_code == 422


def _long_clip(tmp_path, fps, count, size=(320, 180)):
    path = tmp_path / "long.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
    if not writer.isOpened():
        pytest.skip("This OpenCV build lacks an MP4 encoder")
    try:
        for i in range(count):
            image = np.full((180, 320, 3), (20, 120, 20), np.uint8)
            x = 24 + round(20 * i / fps)
            image[35:108, x:x + 20] = (230, 15, 30)
            image[35:108, x + 36:x + 56] = (20, 20, 225)
            writer.write(cv2.resize(image, size, interpolation=cv2.INTER_NEAREST))
    finally:
        writer.release()
    return path.read_bytes()


@pytest.mark.parametrize("fps", [30, 60, 29.97])
def test_ten_second_play_preserves_original_frames(clip, tmp_path, monkeypatch, fps):
    from gridiron_tracking.detect import yolox

    size = (1920, 1080) if fps == 60 else (320, 180)
    scale = 4 if fps == 60 else 1  # 1080p analysis is capped at 1280×720.

    def estimate(samples, level):
        assert sorted(samples) == [0, 50, 99]
        assert samples[0].shape == (180 * scale, 320 * scale, 3)
        matrix = [[8*scale, 0, -320*scale], [0, 18*scale, -378*scale], [0, 0, 1]]
        return SimpleNamespace(matrix=matrix, level="nfl",
                               frame=50, relative=True, method="field test", line_count=5,
                               rms_yards=.1, warnings=[])

    def people(self, image, *args):
        x = int(np.where(image[60*scale, :, 0] > 150)[0][0])
        return [(x+dx*scale, 35*scale, x+(dx+20)*scale, 108*scale, .95) for dx in (0, 36)]

    monkeypatch.setattr(auto_video, "_estimate", estimate)
    monkeypatch.setattr(yolox.OpenCVYoloX, "boxes", people)
    snap = round(fps * 6) + 1
    count = round(fps * 10)
    response = upload(_long_clip(tmp_path, fps, count, size), dict(snap_frame=snap, propagate=False))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "field"
    source, quality = data["provenance"], data["quality"]
    assert source["resampled"] and source["analysis_fps"] == 10
    assert source["analysis_width"] == 320 * scale and source["analysis_height"] == 180 * scale
    assert source["fps"] == pytest.approx(fps) and source["snap_frame"] == snap
    assert source["anchor_frame"] == round(snap - fps)
    assert quality["decoded_frames"] == count and not quality["truncated"]
    assert quality["analysis_frames"] == quality["frames"] == 100
    assert any("Sampled" in warning for warning in data["warnings"])
    moments = {}
    for i, (frame, coverage) in enumerate(zip(data["frames"], data["coverage"]["frames"], strict=True)):
        index = round(snap + (i - 60) * fps / 10)
        assert frame["source_frame"] == coverage["source_frame"] == index
        assert frame["t"] == coverage["t"] == pytest.approx((index - snap) / fps, abs=1e-6)
        moments[frame["t"]] = index
    assert 0 in moments and moments[0] == snap
    assert moments[max(moments)] / fps >= 9.88
    for record in data["movement"].values():
        assert record["peak_speed_t"] in moments
        assert record["closest"]["source_frame"] == moments[record["closest"]["t"]]
        assert record["projection"]["source_frame"] == moments[record["projection"]["t"]]
        assert record["projection"]["t"] == max(moments)


def test_image_only_sampling_and_time_limit(clip, tmp_path, monkeypatch):
    monkeypatch.setattr(auto_video, "_estimate", lambda *args: None)
    media = _long_clip(tmp_path, 30, 480)
    response = upload(media)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "image" and data["provenance"]["fps"] == 30
    assert data["quality"]["truncated"] and data["quality"]["decoded_frames"] == 450
    assert data["quality"]["analysis_frames"] == 150
    assert "15.00 seconds" in data["warnings"][0]
    assert data["frames"][-1]["source_frame"] == data["coverage"]["frames"][-1]["source_frame"] == 447
    assert data["frames"][-1]["t"] == 14.9
    assert upload(media, dict(snap_frame=450)).status_code == 422


def test_sampled_turn_and_engagement_follow_the_original_camera_clock():
    turn = dict(source_frame=2, t=.1)
    event = dict(t_start=-.1, t_first_contact=-.1, t_end=.2, duration=.3, t_down=None)
    data = dict(quality=dict(decoded_frames=4), provenance=dict(fps=10, snap_frame=1, anchor_frame=2),
                frames=[], coverage=dict(frames=[]), interactions=dict(engagements=[event]),
                movement={"t0": dict(peak_speed_t=.1, cut=turn)})
    auto_video.restore_timeline(data, [0, 2, 4, 7], 9, 24, 2)
    assert data["provenance"]["anchor_frame"] == 4
    assert turn == dict(source_frame=4, t=.083333)
    assert data["movement"]["t0"]["peak_speed_t"] == turn["t"]
    assert event["t_start"] == event["t_first_contact"] == -.083333
    assert event["t_end"] == .208333 and event["t_down"] is None
    assert event["duration"] == pytest.approx(7 / 24, abs=1e-6)


@pytest.mark.skipif(not os.getenv("HINDSIGHT_YOLOX_MODEL"), reason="No local YOLOX model")
def test_unpinned_real_detector_and_synthetic_footage():
    studio = video.REPO_ROOT / "packages/replay-engine/hindsight/Studio"
    response = upload((studio / "Drill.mp4").read_bytes())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["coverage"]["peak_verified"] >= 5
    assert data["quality"]["decoded_frames"] == 48
    assert data["provenance"]["calibration"] == "auto"
    assert data["mode"] == "field" and data["provenance"]["relative"]
    assert data["provenance"]["line_count"] >= 3
    assert data["movement"] and data["quality"]["camera_coverage"] >= .75
    assert all({"x", "y", "u", "v"} <= p.keys() for p in data["frames"][0]["players"])


@pytest.mark.skipif(not os.getenv("HINDSIGHT_YOLOX_MODEL"), reason="No local YOLOX model")
def test_unpinned_wide_scrimmage():
    """The wide fixture exposes 22 players with intermittent overlap."""
    studio = video.REPO_ROOT / "packages/replay-engine/hindsight/Studio"
    response = upload((studio / "Scrimmage.mp4").read_bytes())
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "field" and data["provenance"]["calibration"] == "auto"
    assert data["provenance"]["wide"] and data["coverage"]["mode"] == "wide"
    assert data["quality"]["decoded_frames"] == 48
    assert data["quality"]["tracks"] == 22
    coverage = data["coverage"]
    assert coverage["peak_verified"] == coverage["peak_grouped"] == 22
    assert 0 < coverage["full_frames"] < len(data["frames"])
    assert coverage["mean_verified"] >= 19
    for frame, row in zip(data["frames"], coverage["frames"], strict=True):
        assert len(set(row["verified_ids"])) == row["verified"]
        assert set(row["verified_ids"] + row["unverified_ids"]) == {p["id"] for p in frame["players"]}
