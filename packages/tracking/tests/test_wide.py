"""Wide camera regression tests. No detector or footage download is required."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.optimize import linear_sum_assignment

from api.coverage import configure_full_field, summarize_coverage, summarize_image_coverage
from gridiron_tracking.clips import ClipSpec
from gridiron_tracking.detect import Detection
from gridiron_tracking.detect.yolo import YoloDetector, _crowded_region
from gridiron_tracking.pipeline import PipelineConfig, _assemble
from gridiron_tracking.track import FieldTracker
from gridiron_tracking.verify import FrameCheck, VerifyReport
from gridiron_tracking.wide import apply_groups, label_kits, suppress_nested


def test_settings_are_opt_in_and_serializable():
    spec = ClipSpec("clip", "local.mp4")
    assert not spec.track.full_field and spec.detect.tiles == 1
    standard = spec.key("detect")
    assert configure_full_field(spec) is spec
    assert spec.key("detect") != standard
    restored = ClipSpec.from_json(spec.to_json())
    assert restored.track.full_field and restored.detect.tiles == 2
    assert configure_full_field(restored, tiled=False).detect.tiles == 1
    assert not ClipSpec("next", "next.mp4").track.full_field


def test_nested_shadow_and_short_torso_do_not_seed_a_second_player():
    runner = Detection(0, 100, 50, 140, 140, .83)
    shadow = Detection(0, 20, 50, 140, 170, .75)
    torso = Detection(0, 101, 51, 141, 110, .34)
    neighbor = Detection(0, 125, 58, 165, 148, .82)
    assert suppress_nested([runner, shadow, torso, neighbor]) == [runner, neighbor]


def test_dense_crop_needs_several_people_and_artificial_edges_are_trimmed():
    boxes = [Detection(0, 400 + i * 20, 300, 420 + i * 20, 360) for i in range(6)]
    assert _crowded_region(boxes, (1080, 1920))
    assert not _crowded_region(boxes[:5], (1080, 1920))
    assert not _crowded_region(boxes, (480, 640))
    detector = object.__new__(YoloDetector)
    detector.tiles, detector.tile_overlap, detector.trim_tile_edges = 2, .25, True
    detector._predict = lambda im, i, kw, dx, dy: [Detection(i, dx, dy + 30, dx + 20, dy + 80)]
    detections = detector._tiled(np.zeros((600, 900, 3), np.uint8), 0, {})
    # A true camera boundary is allowed, internal tile edges are not.
    assert len(detections) == 2 and all(box.x1 == 0 for box in detections)


def test_referee_stripes_and_weak_jersey_evidence_stay_unassigned():
    pytest.importorskip("cv2")
    image = np.zeros((100, 300, 3), np.uint8)
    image[:, :120] = [168, 37, 20]
    image[:, 120:240] = [215, 215, 215]
    for x in range(240, 300, 8):
        image[:, x:x + 4] = 255
    boxes = {i: [Detection(i, k * 60, 0, k * 60 + 60, 90) for k in range(5)] for i in range(6)}
    assert label_kits({i: image for i in boxes}, boxes) > 35
    for frame in boxes.values():
        assert [d.team for d in frame] == ["teamA", "teamA", "teamB", "teamB", None]
    image[:] = 110
    assert label_kits({i: image for i in boxes}, boxes) == 0
    assert not any(d.team for frame in boxes.values() for d in frame)


def test_opposite_jersey_cannot_take_over_an_established_track():
    tracker = FieldTracker(dt=.1, full_field=True, team_cost=2.)
    for i in range(5):
        tracker.update(i, np.array([[20., 25.]]), teams=["teamA"])
    tracker.update(5, np.array([[20., 25.]]), teams=["teamB"])
    tracker.update(6, np.array([[20.1, 25.], [20.5, 25.]]), teams=["teamB", "teamA"])
    assert len(tracker.tracks) == 2
    assert 5 not in tracker.tracks[0].observations
    assert tracker.tracks[0].position[0] > tracker.tracks[1].position[0]


def test_visible_again_after_occlusion_keeps_id_without_inventing_a_continuous_track():
    tracker = FieldTracker(dt=.1, full_field=True, team_cost=2., max_age=8)
    for i in range(16):
        tracker.update(i, np.empty((0, 2)) if 5 <= i < 11 else np.array([[32., 24.]]))
    track = _assemble(tracker.confirmed(), PipelineConfig(fps=10, full_field=True), 16)
    assert list(track.roster) == ["t0"]
    assert .8 not in track.times
    assert track.frames[0].players.keys() == track.frames[-1].players.keys()


def test_oversubscribed_jersey_is_never_silently_assigned_to_the_other_team():
    ids = [f"t{i}" for i in range(23)]
    track = SimpleNamespace(roster={pid: SimpleNamespace(team="unknown") for pid in ids})
    boxes = {i: [Detection(i, 0, 0, 5, 10, team="teamA" if j < 12 else "teamB")
                 for j in range(23)] for i in range(5)}
    checks = [FrameCheck(t=i / 10, frame_index=i, matched_ids=tuple(ids),
                         matched_boxes={pid: j for j, pid in enumerate(ids)}) for i in boxes]
    report = VerifyReport(frames=checks)
    boxes[0][11].team = boxes[1][11].team = None
    assert apply_groups(track, report, boxes, 50) == 50
    assert track.roster["t11"].team == "unknown"
    assert all(track.roster[pid].team == "teamB" for pid in ids[12:])
    assert len(track.roster) == 23
    boxes[0][10].team = boxes[1][10].team = None
    apply_groups(track, report, boxes, 50)
    assert track.roster["t11"].team == track.roster["t10"].team == "unknown"


def test_partial_coverage_counts_only_distinct_visible_matches():
    players = [dict(id=pid, team=team, u=.4, v=.5) for pid, team in
               [("a", "teamA"), ("b", "teamB"), ("lost", "teamA"), ("other", "unknown")]]
    frames = [dict(t=-.2, source_frame=4, players=players)]
    check = FrameCheck(-.2, 4, duplicate=1, unclaimed=2, matched_ids=("a", "b", "other"))
    result = SimpleNamespace(spec=ClipSpec("clip", "clip.mp4"), report=VerifyReport([check]), team_separation=80)
    coverage = summarize_coverage(result, frames)
    row = coverage["frames"][0]
    assert coverage["peak_verified"] == 3 and coverage["peak_grouped"] == 2
    assert coverage["full_frames"] == 0 and coverage["mode"] == "standard"
    assert row["teamA"] == ["a"] and row["teamB"] == ["b"] and row["unknown"] == ["other"]
    assert row["unverified_ids"] == ["lost"] and row["unclaimed"] == 2 and row["duplicates"] == 1
    result.team_separation = 19
    assert summarize_coverage(result, frames)["peak_grouped"] == 0
    image = summarize_image_coverage(frames, {4: {"b"}}, {4: 3})
    assert image["mode"] == "image" and image["frames"][0]["unknown"] == ["b"]
    assert image["peak_grouped"] == 0 and image["frames"][0]["unclaimed"] == 2


@pytest.mark.skipif(not all(os.getenv(k) for k in ("HINDSIGHT_YOLOX_MODEL", "HINDSIGHT_SCRIMMAGE_TRUTH",
                                                    "HINDSIGHT_SCRIMMAGE_CALIBRATION")),
                    reason="Set local YOLOX-S, solver and calibration paths to check Scrimmage.mp4")
def test_full_scrimmage_tracks_22_people_through_line_contact(tmp_path):
    """Never use the solver for detection, kit assignment, tracking or verification."""
    cv2 = pytest.importorskip("cv2")
    from gridiron_tracking.registration.homography import Homography
    from gridiron_tracking.render import render

    source = Path(__file__).resolve().parents[2] / "replay-engine/hindsight/Studio/Scrimmage.mp4"
    cap = cv2.VideoCapture(str(source))
    width, height = cap.get(3), cap.get(4)
    cap.release()
    calibration = json.loads(Path(os.environ["HINDSIGHT_SCRIMMAGE_CALIBRATION"]).read_text())
    points = calibration["points"]
    transform = Homography.fit([(p["x"], p["y"]) for p in points],
                               [(p["u"] * width, p["v"] * height) for p in points])
    spec = configure_full_field(ClipSpec("scrimmage", str(source), start=0, stop=48, snap_frame=0))
    spec.detect.backend = "yolox"
    spec.detect.weights = os.environ["HINDSIGHT_YOLOX_MODEL"]
    spec.track.ball = False
    spec.register.mode, spec.register.level = "pinned", "nfl"
    spec.register.propagate = False
    spec.register.homography = transform.H.tolist()
    result = render(spec, root=tmp_path, emit_video=False)
    track = result.track
    ids = list(track.roster)
    assert len(ids) == 22 and len(track.frames) == 20
    assert all(set(f.players) == set(ids) for f in track.frames)
    assert .9 <= result.agreement < 1
    assert max(f.on_player for f in result.report.frames) == 22
    assert min(f.on_player for f in result.report.frames[:2]) < 22

    # Match once on frame zero. Verify every subsequent assignment independently
    # against the first mapping, so crossing two linemen cannot pass unnoticed.
    truth = json.loads(Path(os.environ["HINDSIGHT_SCRIMMAGE_TRUTH"]).read_text())
    expected = np.empty((20, 22, 2))
    for j, person in enumerate(truth):
        for axis, (key, offset) in enumerate((("Z", 59.15), ("X", 23.1))):
            path = [s["origin"][key] + offset for s in person["frames"]]
            expected[:, j, axis] = np.interp(track.times, np.arange(len(path)) / 24, path)
    actual = np.asarray([[[f.players[p].x, f.players[p].y] for p in ids] for f in track.frames])
    distance = np.linalg.norm(actual[:, :, None] - expected[:, None, :], axis=-1)
    mapping = linear_sum_assignment(distance[0])[1]
    for frame in distance[1:]:
        np.testing.assert_array_equal(linear_sum_assignment(frame)[1], mapping)
    for side in (False, True):
        members = [track.roster[ids[i]].team for i, j in enumerate(mapping) if truth[j]["away"] == side]
        assert len(members) == 11 and len(set(members)) == 1
    assert {p.team for p in track.roster.values()} == {"teamA", "teamB"}
    errors = distance[:, np.arange(22), mapping]
    assert errors.mean() < .35 and np.quantile(errors, .95) < .75 and errors.max() < 1.5
