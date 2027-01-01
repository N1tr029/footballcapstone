"""Per-person estimates, including ragged tracks, ambiguous kits and camera holes."""
import json
import math
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api import video
from api.movement import summarize_movement


def _frames(*paths):
    return [
        dict(t=round((i - 6) / 10, 1), source_frame=i * 3, players=[
            dict(id=pid, team=team, x=path[i][0], y=path[i][1], u=.5, v=.5)
            for pid, team, path in paths if i < len(path) and path[i] is not None
        ]) for i in range(max(len(path) for _, _, path in paths))
    ]


def _measure(frames, *, unverified=(), noise=.35):
    matched = {f["source_frame"]: {p["id"] for p in f["players"]} for f in frames}
    ids = set.union(*matched.values())
    for index, pid in unverified:
        matched[frames[index]["source_frame"]].discard(pid)
    return summarize_movement(frames, ids, matched, noise)


def test_straight_run_and_sustained_speed():
    path = [(5 + i / 2, 10) for i in range(16)]
    data = _measure(_frames(("r", "unknown", path)))["r"]
    assert data == dict(observed_seconds=1.5, path_yards=7.5, peak_speed_yps=5,
                        peak_speed_t=-.1, cut=None, closest=None)


def test_partial_matches_survive_without_a_raw_detection_cache():
    path = [(40 + i/2, 20) for i in range(12)]
    frames = _frames(("runner", "teamA", path), ("unmatched", "teamB", path))
    report = SimpleNamespace(
        players={"runner": SimpleNamespace(agreement=1.), "unmatched": SimpleNamespace(agreement=0.)},
        frames=[SimpleNamespace(frame_index=f["source_frame"], matched_ids=("runner",)) for f in frames],
    )
    result = SimpleNamespace(agreement=.8, report=report, n_frames=34,
                             spec=SimpleNamespace(track=SimpleNamespace(measurement_noise=.35)))
    data = video._movement(result, frames, 30, .01, [])
    assert data["runner"]["observed_seconds"] == 1.1
    assert data["runner"]["peak_speed_yps"] == 5.
    assert data["unmatched"]["observed_seconds"] == 0.
    assert data["unmatched"]["projection"] is None


def test_right_angle_has_a_snap_relative_time_and_a_source_frame():
    path = [(min(i, 8) / 2, max(0, i - 8) / 2) for i in range(16)]
    data = _measure(_frames(("r", "teamA", path)))["r"]
    assert data["path_yards"] == 7.5
    assert data["cut"] == dict(degrees=90, t=.2, source_frame=24)


@pytest.mark.parametrize("angle,speed,noise", [
    (35, 7, .35),  # gentle bend
    (90, 2, .35),  # not enough displacement on either side
    (55, 4, .65),  # angle smaller than endpoint uncertainty
])
def test_require_signal_above_tracking_noise(angle, speed, noise):
    theta = math.radians(angle)
    path = [(speed * (min(i, 0) + math.cos(theta) * max(i, 0)) / 10,
             speed * math.sin(theta) * max(i, 0) / 10) for i in range(-5, 6)]
    assert _measure(_frames(("r", "teamA", path)), noise=noise)["r"]["cut"] is None


def test_stationary_jitter_and_one_bad_hop_do_not_become_sprint_speed():
    jitter = [(i % 2 * .25, i % 3 * .1) for i in range(25)]
    jump = [(5, 6)] * 5 + [(6.2, 6)] * 6
    data = _measure(_frames(("r", "unknown", jitter), ("s", "unknown", jump)))
    assert data["r"]["path_yards"] is None
    assert data["r"]["peak_speed_yps"] is None
    assert data["s"]["peak_speed_yps"] is None
    assert all(r["cut"] is None and r["closest"] is None for r in data.values())


def test_one_misplaced_footpoint_is_not_a_sixty_degree_turn():
    path = [(.34 * i, 1 if i == 5 else 0) for i in range(11)]
    assert _measure(_frames(("r", "teamA", path)))["r"]["cut"] is None


@pytest.mark.parametrize("fault", ["missing", "offscreen", "camera", "teleport", "detector"])
def test_never_cross_a_gap_or_an_id_jump(fault):
    path = [(10 + i * .5, 10) for i in range(15)]
    frames = _frames(("r", "teamA", path))
    unverified = []
    for i in range(6, 9):
        p = frames[i]["players"][0]
        if fault == "missing":
            frames[i]["players"].clear()
        elif fault == "offscreen":
            p.pop("u")
            p.pop("v")
        elif fault == "camera":
            frames[i]["players"].clear()
        elif fault == "teleport":
            p["y"] = 30
        else:
            unverified.append((i, "r"))
    if fault == "camera":
        del frames[6:9]
    data = _measure(frames, unverified=unverified)["r"]
    assert data["observed_seconds"] == 1.0
    assert data["path_yards"] == 5
    assert data["peak_speed_yps"] == 5 and data["cut"] is None


def test_nearest_requires_opposing_color_and_three_consecutive_independent_matches():
    path = [(10 + i * .5, 10) for i in range(11)]
    gap = [4, 3.5, 3, 2, 1.5, 1, 1.6, 2, 3, 4, 5]
    other = [(x, y + gap[i]) for i, (x, y) in enumerate(path)]
    frames = _frames(("a", "teamA", path), ("b", "teamB", other),
                     ("c", "teamA", [(x, y - .1) for x, y in path]),
                     ("d", "unknown", [(x, y + .1) for x, y in path]))
    data = _measure(frames)
    assert data["a"]["closest"] == dict(id="b", yards=1.5, t=-.2, source_frame=12)
    assert data["b"]["closest"]["id"] == "a"
    assert data["d"]["closest"] is None
    partial = _measure(frames, unverified=[(i, "b") for i in (2, 5, 8)])
    assert partial["a"]["closest"] is None
    assert partial["b"]["path_yards"] is not None


def test_insufficient_tracks_have_the_same_schema():
    path = [(i * .5, 5) for i in range(12)]
    frames = _frames(("short", "teamA", path[:5]), ("unreliable", "teamB", path))
    data = summarize_movement(frames, {"short"}, {3 * i: {"short", "unreliable"} for i in range(12)})
    empty = dict(observed_seconds=0, path_yards=None, peak_speed_yps=None,
                 peak_speed_t=None, cut=None, closest=None)
    assert data == {"short": empty, "unreliable": empty}


@pytest.mark.parametrize("fps,agreement,rms", [(8, 1, 0), (30, .5, 0), (30, 1, .9)])
def test_weak_alignment_or_repeated_source_samples_withhold_estimates(fps, agreement, rms):
    pytest.importorskip("scipy")
    frames = _frames(("r", "teamA", [(i * .5, 5) for i in range(12)]))
    warnings = []
    data = video._movement(SimpleNamespace(agreement=agreement), frames, fps, rms, warnings)
    assert data["r"]["path_yards"] is None and warnings


@pytest.mark.skipif(not (os.getenv("HINDSIGHT_DRILL_TRUTH") and os.getenv("HINDSIGHT_YOLOX_MODEL")),
                    reason="Set both HINDSIGHT_DRILL_TRUTH and HINDSIGHT_YOLOX_MODEL for local movement QA")
def test_actual_drill_movement():
    """Infer first, then check movement against the independently generated trajectories."""
    import numpy as np
    from scipy.optimize import linear_sum_assignment

    studio = video.REPO_ROOT / "packages/replay-engine/hindsight/Studio"
    app = FastAPI()
    app.include_router(video.router)
    with TestClient(app) as client:
        response = client.post("/analysis/video",
                               files={"video": ("Drill.mp4", (studio / "Drill.mp4").read_bytes(), "video/mp4")},
                               data={"calibration": (studio / "Calibration.json").read_text()})
    assert response.status_code == 200, response.text
    doc = response.json()
    assert len(doc["movement"]) == 6
    truth = json.loads(Path(os.environ["HINDSIGHT_DRILL_TRUTH"]).read_text())
    times = np.array([frame["t"] for frame in doc["frames"]])
    expected = np.empty((len(times), 6, 2))
    for j, player in enumerate(truth):
        for axis, (key, offset) in enumerate((("Z", 59.15), ("X", 23.1))):
            path = [sample["origin"][key] + offset for sample in player["frames"]]
            expected[:, j, axis] = np.interp(times, np.arange(48) / 24, path)
    first = doc["frames"][0]["players"]
    actual = np.array([[p["x"], p["y"]] for p in first])
    assignment = linear_sum_assignment(np.linalg.norm(expected[0, :, None, :] - actual[None, :, :], axis=-1))[1]
    index = {first[k]["id"]: j for j, k in enumerate(assignment)}
    for pid, j in index.items():
        stats = doc["movement"][pid]
        reference = expected[:, j, :]
        peak = np.linalg.norm(reference[5:] - reference[:-5], axis=1).max() * 2
        assert stats["peak_speed_yps"] == pytest.approx(peak, abs=.4)
        assert stats["cut"] is None  # gentle courses in Drill.cs
        assert 1 <= stats["observed_seconds"] <= 1.9
        if stats["observed_seconds"] == 1.9:
            length = np.linalg.norm(np.diff(reference, axis=0), axis=1).sum()
            assert stats["path_yards"] == pytest.approx(length, abs=.4)
        else:
            assert stats["path_yards"] <= (peak + .4) * stats["observed_seconds"]
        gap = stats["closest"]
        i, other = int(round(gap["t"] * 10)), index[gap["id"]]
        assert truth[other]["away"] != truth[j]["away"]
        assert gap["yards"] == pytest.approx(math.dist(reference[i], expected[i, other]), abs=.9)
