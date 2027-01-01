import json
import sqlite3
from contextlib import closing

import pytest

from scripts import benchmark_film_set as bench


def test_windows_player_paths_and_fingerprints(tmp_path, monkeypatch):
    monkeypatch.delenv("HINDSIGHT_BENCHMARK_ATHLETE", raising=False)
    root = tmp_path / "Hindsight Desktop"
    player = root / "Hindsight.exe"
    data = root / "Hindsight_Data"
    backend = data / "Backend/HindsightBackend.exe"
    resources = backend.parent / "_internal/resources"
    for path in (player, data / "Managed/Assembly-CSharp.dll", backend,
                 resources / "data/models/yolo11s.pt", resources / "packages/tracking/models/carrier.joblib"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")
    assert bench.desktop_paths(root) == bench.desktop_paths(player) == (player, data, backend)
    before = bench.build_hashes(root)
    assert len(before) == 5 and before == bench.build_hashes(player)
    (data / "Managed/Assembly-CSharp.dll").write_bytes(b"updated")
    assert bench.build_hashes(player) != before
    reader = resources.parent / "jersey-ocr.exe"
    reader.write_bytes(b"ocr")
    assert bench.build_hashes(player)["Hindsight_Data/Backend/_internal/jersey-ocr.exe"] == bench.file_hash(reader)
    monkeypatch.setenv("HINDSIGHT_BENCHMARK_ATHLETE", str(tmp_path))
    (tmp_path / "Varsity.bytes").write_bytes(b"mesh")
    with pytest.raises(ValueError, match="Folds"):
        bench.build_hashes(player)
    folds = tmp_path / "Folds.bytes"
    folds.write_bytes(b"folds")
    assert bench.build_hashes(player)["Athlete/Folds.bytes"] == bench.file_hash(folds)


def case(tmp_path, name="a", *, game="game", split="development", data=None):
    film = tmp_path / (name + ".mp4")
    film.write_bytes(data or name.encode())
    return dict(id=name, game=game, view="wide", split=split, film=str(film),
                timeout=120, sha256=bench.file_hash(film))


def manifest(tmp_path, cases):
    path = tmp_path / "films.json"
    path.write_text(json.dumps(cases))
    return bench.load_manifest(path)


def test_keep_game_and_all_cuts_in_one_split(tmp_path):
    first, second = case(tmp_path), case(tmp_path, "b")
    assert len(manifest(tmp_path, [first, second])) == 2
    with pytest.raises(ValueError, match="single split"):
        manifest(tmp_path, [first, dict(second, split="holdout")])
    with pytest.raises(ValueError, match="duplicate"):
        manifest(tmp_path, [first, case(tmp_path, "copy", game="different", data=b"a")])
    with pytest.raises(ValueError, match="source hash"):
        manifest(tmp_path, [dict(first, film=second["film"])])
    with pytest.raises(ValueError, match="invalid film"):
        manifest(tmp_path, [dict(first, id="../x")])


def labels():
    return dict(sourceWidth=100, sourceHeight=100, clip="old-id", frames={
        str(i): {"athletes": [{"x": 5, "y": 7, "person": "runner"}]} for i in range(3)})


def track(name, start, stop):
    return {"roster": {"p": {}}, "frames": [1],
            "meta": {"clip": {"name": name, "start_frame": start, "stop_frame": stop},
                     "identity": {"sourceBoxes": {str(start): {"p": [1, 1, 10, 10]}}}}}


def test_missing_frames_and_cuts_cannot_inflate_visibility_or_identity():
    raw = track("first", 0, 1)
    scores = bench.visibility(labels(), [raw, track("second", 1, 3)])
    assert scores["matched"] == 2 and scores["visible"] == 3
    assert (scores["sameLinks"], scores["changedLinks"], scores["missingLinks"]) == (0, 1, 1)
    with pytest.raises(ValueError, match="overlapping"):
        bench.visibility(labels(), [raw, raw])


def test_no_job_still_counts_all_labels_and_the_first_frame(tmp_path):
    c = case(tmp_path)
    path = tmp_path / "marks.json"
    path.write_text(json.dumps(dict(labels(), sourceSha256="other")))
    with pytest.raises(ValueError, match="labels"):
        manifest(tmp_path, [dict(c, labels=str(path))])
    path.write_text(json.dumps(dict(labels(), sourceSha256=c["sha256"])))
    checked, = manifest(tmp_path, [dict(c, labels=str(path))])
    (tmp_path / "viewer.log").write_text("[Upload timing] First frame 200 ms\n")
    row = bench.inspect_upload(tmp_path, checked)
    assert row["outcome"] == "invalid" and row["playerSeconds"]["First frame"] == .2
    assert row["visibility"]["matched"] == 0 and row["visibility"]["missingLinks"] == 2
    assert bench.summarize([row])["recordings"] == 1


def test_game_weighting_and_unlabeled_holdout(tmp_path):
    rows = []
    for i, (game, matched) in enumerate([("a", 0), ("a", 0), ("b", 1), ("c", None)]):
        split = "development" if i < 3 else "holdout"
        row = bench.inspect_upload(tmp_path, case(tmp_path, str(i), game=game, split=split))
        if matched is not None:
            row["visibility"] = dict(visible=1, matched=matched, sameLinks=0, changedLinks=0, missingLinks=0)
        rows.append(row)
    summary = bench.report(rows, {})["splits"]
    assert summary["development"]["coverageGameMean"] == .5
    assert summary["development"]["continuityGameMean"] is None
    assert summary["holdout"]["coverageGameMean"] is None
    assert summary["holdout"]["recordings"] == 1


def library(root, state, cached=False):
    video = "123456789abc"
    name = "upload_" + video + "_01"
    source = case(root)
    (root / "uploads").mkdir()
    (root / "uploads" / (video + ".mp4")).write_bytes(b"a")
    output = root / "runs" / name
    output.mkdir(parents=True)
    specs = root / "clips/specs"
    specs.mkdir(parents=True)
    (specs / (name + ".json")).write_text(json.dumps(dict(name=name, register=dict(mode="auto"), track={})))
    (output / "track.json").write_text(json.dumps(track(name, 0, 3)))
    (output / "film-tracks.json").write_text(json.dumps({"tracks": [{"samples": [1]}]}))
    play = dict(clip=name, analysisReady=False, hasTrack=state == "ready",
                stages=dict(detect="cached" if cached else "computed", register="computed", track="computed"))
    job = dict(videoId=video, id="id", attempt=1, state="done", result={"plays": [play]})
    if state == "none":
        job.update(state="failed", error="ValueError: no playable field shot found automatically")
    if state == "running":
        job.update(state="running", result=None)
    with closing(sqlite3.connect(root / "runs/video-jobs.sqlite3")) as db, db:
        db.execute("CREATE TABLE jobs(video_id, kind, document)")
        db.execute("INSERT INTO jobs VALUES (?, 'analyze', ?)", (video, json.dumps(job)))
        db.execute("CREATE TABLE play_jobs(ticket, ordinal, clip, start, stop, fps, state, result)")
        if state != "none":
            db.execute("INSERT INTO play_jobs VALUES ('id', 1, ?, 0, 3, 30, ?, ?)", (name, state, json.dumps(play)))
    return source


@pytest.mark.parametrize("state,outcome", [("none", "no-field-shot"), ("running", "timeout"),
                                           ("film", "film-only"), ("ready", "unverified-replay")])
def test_keep_rejected_incomplete_and_film_results(tmp_path, state, outcome):
    row = bench.inspect_upload(tmp_path, library(tmp_path, state), "timeout" if state == "running" else None)
    assert row["outcome"] == outcome
    assert len(row["shots"]) == (0 if state == "none" else 1)
    assert bench.summarize([row])["verifiedSplit"] == 0


def test_cached_detection_is_invalid(tmp_path):
    row = bench.inspect_upload(tmp_path, library(tmp_path, "ready", cached=True))
    assert row["outcome"] == "invalid"


def test_per_recording_losses_cannot_cancel_across_games(tmp_path):
    c = library(tmp_path, "ready")
    (tmp_path / "viewer.log").write_text("[Upload timing] Split view 1024 ms\n"
                                        "[Upload timing] Shot 1 3D finish=55\n[Upload timing] Checked all shots\n")
    before = bench.inspect_upload(tmp_path, c)
    (tmp_path / "shot-1.jpg").write_bytes(b"example")
    after = bench.inspect_upload(tmp_path, c)
    assert after["outcome"] == "verified"
    pair1 = [after, dict(before, id="b")]
    pair2 = [before, dict(after, id="b")]
    assert bench.regressions(bench.report(pair1, {}), pair2) == ["a lost verifiedSplit"]
    with pytest.raises(ValueError, match="inputs changed"):
        bench.regressions(bench.report([before], {}), [dict(after, split="holdout")])


def test_missing_paint_is_not_counted_as_a_pass(tmp_path):
    case = library(tmp_path, "ready")
    spec = next((tmp_path/"clips/specs").glob("*.json"))
    registration = json.loads(spec.read_text())
    registration["register"]["min_paint"] = 1.6
    spec.write_text(json.dumps(registration))
    path = next((tmp_path/"runs").glob("*/track.json"))
    raw = json.loads(path.read_text())
    raw["meta"]["clip"]["calibration_frame"] = 0
    raw["meta"]["registration"] = {"paint_alignment_samples": {"0": 2.1, "1": None, "2": 1.2}}
    path.write_text(json.dumps(raw))
    shot, = bench.inspect_upload(tmp_path, case)["shots"]
    assert shot["fieldCheck"] == dict(minimum=1.6, anchor=0, samples=3,
                                      aligned=1, weakFrames=[2], unscoredFrames=[1])


def test_queue_matches_log_by_ordinal_and_upload_by_contents(tmp_path):
    from scripts.benchmark_desktop_queue import audit

    root = tmp_path / "Library"
    root.mkdir()
    first = library(root, "none")
    second = case(tmp_path, "b")
    with closing(sqlite3.connect(root / "runs/video-jobs.sqlite3")) as db, db:
        vid = "abcdef123456"
        (root / "uploads" / (vid + ".mp4")).write_bytes(b"b")
        job = dict(videoId=vid, id="second", attempt=1, state="failed",
                   error="no playable field shot found automatically")
        db.execute("INSERT INTO jobs VALUES (?, 'analyze', ?)", (vid, json.dumps(job)))
    for name in ["01", "02"]:
        (tmp_path / name).mkdir()
    (tmp_path / "viewer.log").write_text(
        "[Film queue] Begin 1\n[Upload timing] First frame 250 ms\n[Film queue] End 1\n"
        "[Film queue] Begin 2\n[Upload timing] First frame 420 ms\n[Film queue] End 2\n"
    )
    with pytest.raises(ValueError, match="missing upload"):
        audit(tmp_path, [first], {})
    rows = audit(tmp_path, [second, first], {})
    assert [row["playerSeconds"]["First frame"] for row in rows] == [.25, .42]
    assert [row["outcome"] for row in rows] == ["no-field-shot", "no-field-shot"]
    assert [row["id"] for row in rows] == ["b", "a"]
    assert bench.inspect_upload(root, first)["outcome"] == "invalid"
