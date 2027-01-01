"""Local decode, detection, calibration and export without network access."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import __main__ as cli, field
from gridiron_tracking.clips import ClipSpec
from gridiron_tracking.registration import vision
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.render import _register, render

cv2 = pytest.importorskip("cv2")


def test_camera_moves_both_ways_from_selected_frame_even_from_cache(tmp_path, monkeypatch):
    img = np.random.default_rng(461).integers(0, 255, (180, 320, 3), dtype=np.uint8)
    frames = {i: cv2.warpAffine(img, np.float32([[1, 0, 3*(i-13)], [0, 1, 0]]), (320, 180))
              for i in range(11, 18)}
    spec = ClipSpec("moving", "moving.mp4", start=11, stop=18)
    spec.register.candidate_frames = [13]
    spec.register.resnap = False
    fit = SimpleNamespace(homography=Homography(np.eye(3)), reading=SimpleNamespace(level="college"),
                          spec=field.NCAA, paint=3.0, problems=[], correspondences=[], summary=lambda: "fit")
    monkeypatch.setattr(vision, "auto_register", lambda *a, **kw: fit)

    for expected in ("computed", "cached"):
        _, sp, stage, problems, reg = _register(spec, frames, 18, tmp_path, set(), print)
        assert (stage, sp, problems, reg.anchor_frame) == (expected, field.NCAA, [], 13)
        for i in frames:
            np.testing.assert_allclose(reg.at(i).to_image([[120, 90]]),
                                       [[120 + (i-13)*3, 90]], atol=.5)


@pytest.fixture
def local_clip(tmp_path, monkeypatch):
    video = tmp_path / "field.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 24.0, (320, 180))
    assert writer.isOpened()
    for _ in range(20):
        writer.write(np.full((180, 320, 3), [20, 90, 50], np.uint8))
    writer.release()
    weights = tmp_path / "weights.onnx"
    weights.write_bytes(b"test")
    spec = ClipSpec("field", str(video), start=2, stop=19, snap_frame=7)
    spec.detect.weights = str(weights)
    spec.detect.backend = "yolox"
    spec.register.mode = "pinned"
    spec.register.propagate = False
    spec.register.homography = np.diag([4., 4., 1.]).tolist()
    spec.track.ball = spec.track.teams = False

    def check_input(blob):
        assert blob.shape == (1, 3, 640, 640)
        np.testing.assert_allclose(blob[0, :, 20, 20], [50, 90, 20], atol=6)
        np.testing.assert_allclose(blob[0, :, 360, 20], [114]*3)

    # Replace just the network. Decode, preprocessing, grid decode, NMS, field
    # projection, association, verification and JSON serialization are real.
    raw = np.zeros((1, 8400, 85), np.float32)
    # A person with feet at (160, 120), a duplicate and a different class.
    raw[0, 1640, :6] = [0, 0, np.log(10), np.log(20), .9, .9]
    raw[0, 1641, :6] = [-1, 0, np.log(10), np.log(20), .8, .8]
    raw[0, 1620, [4, 6]] = .95
    net = SimpleNamespace(setInput=check_input, forward=lambda: raw)
    monkeypatch.setattr(cv2.dnn, "readNetFromONNX", lambda _: net)
    return spec, raw


def test_analysis_only_snap_cache_and_failed_rerun(local_clip, tmp_path):
    spec, _ = local_clip
    out = spec.run_dir(tmp_path)
    result = render(spec, root=tmp_path, emit_video=False)
    assert result.video is None and not list(out.glob("*.mp4"))
    assert json.loads((out / "status.json").read_text())["state"] == "ready"
    assert result.agreement == pytest.approx(1.)
    meta = result.track.meta["video"]
    assert (meta["source_frame_start"], meta["source_frame_stop"], meta["source_snap_frame"]) == (2, 19, 7)
    assert meta["detector"] == "yolox"
    assert [f.t for f in result.track.frames if "ball_snap" in f.events] == [0.]
    for frame in result.track.frames:
        (player,) = frame.players.values()
        np.testing.assert_allclose([player.x, player.y], [40, 30], atol=.01)
    assert render(spec, root=tmp_path, emit_video=False).stages["detect"] == "cached"
    previous = (out / "track.json").read_bytes()
    with pytest.raises(ValueError, match="pixel budget"):
        render(spec, root=tmp_path, emit_video=False, max_decoded_pixels=320*180*16)
    assert json.loads((out / "status.json").read_text())["state"] == "failed"
    assert (out / "track.json").read_bytes() == previous
    target = tmp_path / "export"
    assert cli.main(["unity", spec.name, "--runs", str(tmp_path), "--unity-dir", str(target)]) != 0
    assert not (target / "index.json").exists()


def test_no_detections_is_an_unsuccessful_cli_run(local_clip, tmp_path):
    spec, raw = local_clip
    raw.fill(0.)
    spec.save(tmp_path)
    assert cli.main(["--spec-dir", str(tmp_path), "render", spec.name, "--no-video",
                     "--out", str(tmp_path)]) != 0
    state = json.loads((spec.run_dir(tmp_path) / "status.json").read_text())
    assert state["state"] == "failed"
    assert "no confirmed player tracks" in " ".join(state["problems"])


def test_changed_local_inputs_invalidate_caches(local_clip, tmp_path):
    spec, _ = local_clip
    det, reg = spec.key("detect"), spec.key("register")
    (tmp_path / "weights.onnx").write_bytes(b"new version")
    assert spec.key("detect") != det and spec.key("register") == reg
    det = spec.key("detect")
    (tmp_path / "field.mp4").write_bytes(b"replacement")
    assert spec.key("detect") != det and spec.key("register") != reg


def test_cli_add_can_select_local_weights_and_skip_ball(local_clip, tmp_path):
    spec, _ = local_clip
    assert cli.main(["--spec-dir", str(tmp_path), "add", "local", spec.video,
                     "--yolox", spec.detect.weights, "--players-only"]) == 0
    saved = ClipSpec.load("local", tmp_path)
    assert saved.detect.backend == "yolox"
    assert saved.detect.weights == spec.detect.weights
    assert saved.track.ball is False


def test_single_visible_jersey_cannot_vote_for_an_occluded_neighbour():
    from gridiron_tracking.contract import PlayTrack, PlayerFrame, RosterEntry, TrackingFrame
    from gridiron_tracking.render import _Static, _teams

    img = np.zeros((100, 100, 3), np.uint8)
    img[10:70, 5:35, 2] = 255
    img[10:70, 65:95, 0] = 255
    boxes = [(5, 10, 35, 70), (65, 10, 95, 70)]
    points = {"hidden": 26., "red": 20., "blue": 80.}
    players = {key: PlayerFrame(x=x, y=70.) for key, x in points.items()}
    reg = _Static(Homography(np.eye(3)), field.NFL, (100, 100))
    assignments = []
    for order in [boxes, boxes[::-1]]:
        track = PlayTrack(roster={k: RosterEntry(id=k, team="kitA") for k in points},
                          frames=[TrackingFrame(t=0., players=players)])
        _teams(ClipSpec("test", "test"), track, {0: img}, {0: order}, reg, 10., 0, print)
        assignments.append({k: entry.team for k, entry in track.roster.items()})
    assert assignments[0] == assignments[1]
    assert assignments[0]["hidden"] == "unknown"
    assert {assignments[0]["red"], assignments[0]["blue"]} == {"teamA", "teamB"}
