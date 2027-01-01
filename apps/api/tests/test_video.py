"""The frontend's upload, calibration, analysis-job and playback contract."""
import json
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

import api.video as video
from api.main import app
from gridiron_tracking.clips import ClipSpec
from gridiron_tracking.contract import PlayTrack, TrackingFrame
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.registration.vision import AutoRegistration
from gridiron_tracking import field


@pytest.fixture
def source_video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "source.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (320, 180))
    assert writer.isOpened()
    for _ in range(12):
        writer.write(np.full((180, 320, 3), (40, 110, 40), np.uint8))
    writer.release()
    return path


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(video, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(video, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(video, "SPEC_DIR", tmp_path / "specs")
    monkeypatch.setattr(video, "RUNS", tmp_path / "runs")
    with TestClient(app) as client:
        yield client


def _clip(client, source_video):
    uploaded = client.post("/video/uploads", files={"file": ("play.mp4", source_video.read_bytes(), "video/mp4")},data={"autoAnalyze":"false"})
    assert uploaded.status_code == 200
    request = {"videoId": uploaded.json()["videoId"], "name": "play", "startFrame": 0,
               "stopFrame": 12, "snapFrame": 0, "level": "college"}
    response = client.post("/video/clips", json=request)
    assert response.status_code == 200
    return request, uploaded.json()


def _finished(client, job_id):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/video/jobs/{job_id}")
        assert response.status_code == 200
        state = response.json()
        if state["state"] not in ("queued", "running"):
            return state
        time.sleep(.01)
    pytest.fail("analysis job did not finish")


def test_player_payload_is_reused_only_until_a_clip_input_changes(client, source_video, monkeypatch):
    _clip(client, source_video)
    track = video.RUNS / "play/track.json"
    track.parent.mkdir(parents=True, exist_ok=True)
    track.write_text("{}")
    calls = []

    def build(name, *, summary=None):
        calls.append(name)
        if summary is not None:
            summary.update(analysisReady=True, rosterSize=22)
        return {"generation": len(calls), "analysisReady": True}

    monkeypatch.setattr(video, "_public_play", build)
    ready, encoded = video._player_payload("play")
    assert ready["analysisReady"]
    assert video._review_summary("play") == {"analysisReady": True, "rosterSize": 22}
    response = client.get("/video/clips/play/tracking")
    assert response.content == encoded and response.json()["generation"] == 1
    spec = video.SPEC_DIR / "play.json"
    source = video._source_path(video._load_clip("play"))
    model = video.REPO_ROOT / "packages/counterfactual/models/short_motion.joblib"
    model.parent.mkdir(parents=True, exist_ok=True)
    for generation, path in enumerate((spec, source, track, model), 2):
        # Atomic replacements can have both the same name and size.
        tmp = path.with_suffix(".replace")
        tmp.write_bytes(path.read_bytes() if path.is_file() else b"model")
        tmp.replace(path)
        assert client.get("/video/clips/play/track").json()["generation"] == generation
    assert calls == ["play"] * 5


def test_upload_metadata_source_and_motion_tracking_defaults(client, source_video):
    request, uploaded = _clip(client, source_video)
    assert uploaded["media"] == {"fps": 30, "frameCount": 12, "width": 320, "height": 180, "seconds": .4}
    assert client.get(uploaded["sourceUrl"]).content == source_video.read_bytes()
    spec = ClipSpec.load("play", video.SPEC_DIR)
    assert spec.track.ball_motion and spec.track.pre_teams
    assert not spec.track.ball and not spec.track.carrier
    assert spec.track.identity_mode=="flow"
    assert client.get("/video/clips").json()["clips"][0]["hasTrack"] is False
    manual = {**request,"name":"slow","identity":"sam2"}
    assert client.post("/video/clips",json=manual).status_code == 200
    assert ClipSpec.load("slow",video.SPEC_DIR).track.identity_mode=="sam2"


def test_uploaded_filename_survives_into_the_replay_library(client, source_video):
    request, uploaded = _clip(client, source_video)
    spec = ClipSpec.load("play", video.SPEC_DIR)
    spec.title = "Uploaded play 1"
    spec.save(video.SPEC_DIR)
    row = client.get("/video/clips").json()["clips"][0]
    assert row["sourceFilename"] == "play.mp4"
    assert row["sourceVideoId"] == uploaded["videoId"]
    assert row["displayTitle"] == "play.mp4 · Play 1"
    assert row["title"] == "Uploaded play 1", "existing API titles must remain compatible"
    request["name"] = "second_clip"
    assert client.post("/video/clips", json=request).status_code == 200
    rows = client.get("/video/clips").json()["clips"]
    assert len(rows) == 2
    assert {clip["sourceVideoId"] for clip in rows} == {uploaded["videoId"]}, "Clips must remain grouped under their original upload"


def test_reupload_reuses_the_source_and_inference_cache_location(client, source_video):
    contents = source_video.read_bytes()
    first = client.post("/video/uploads", files={"file": ("first.mp4", contents)}, data={"autoAnalyze": "false"}).json()
    second = client.post("/video/uploads", files={"file": ("renamed.mp4", contents)}, data={"autoAnalyze": "false"}).json()
    assert second["videoId"] == first["videoId"]
    assert second["sourceUrl"] == first["sourceUrl"]
    assert len(list(video.UPLOADS.iterdir())) == 1


def test_duplicate_upload_does_not_queue_another_gpu_analysis(client, source_video, monkeypatch):
    from threading import Event

    started, release = Event(), Event()

    def analyze(vid):
        started.set()
        release.wait(10)
        return {"videoId": vid, "plays": []}

    monkeypatch.setattr(video, "_analyze_video", analyze)
    try:
        first = client.post("/video/uploads", files={"file": ("first.mp4", source_video.read_bytes())}).json()
        assert started.wait(5)
        second = client.post("/video/uploads", files={"file": ("again.mp4", source_video.read_bytes())}).json()
        assert second["analysisJobId"] == first["analysisJobId"]
    finally:
        release.set()
    assert _finished(client, first["analysisJobId"])["state"] == "done"


def test_upload_is_not_published_until_validated_even_during_concurrent_reupload(client, source_video, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event, Lock

    copied, release, lock = Event(), Event(), Lock()
    original_copy = video.shutil.copyfileobj
    first_copy = True

    def pause_first_copy(source, target):
        nonlocal first_copy
        with lock:
            pause = first_copy
            first_copy = False
        original_copy(source, target)
        target.flush()
        if pause:
            copied.set()
            assert release.wait(5)

    monkeypatch.setattr(video.shutil, "copyfileobj", pause_first_copy)
    contents = source_video.read_bytes()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(client.post, "/video/uploads", files={"file": ("first.mp4", contents)},
                              data={"autoAnalyze": "false"})
        try:
            assert copied.wait(5)
            assert client.get("/video/uploads").json()["videos"] == []
            second = client.post("/video/uploads", files={"file": ("again.mp4", contents)},
                                 data={"autoAnalyze": "false"})
            assert second.status_code == 200
        finally:
            release.set()
        first = pending.result(timeout=5)
    assert first.status_code == 200
    assert first.json()["videoId"] == second.json()["videoId"]
    assert client.get(second.json()["sourceUrl"]).content == contents
    assert len(list(video.UPLOADS.iterdir())) == 1
    assert not list(video.UPLOADS.parent.glob(".*.uploading*"))


def test_invalid_video_is_refused_and_removed(client):
    response = client.post("/video/uploads", files={"file": ("bad.mp4", b"not a video", "video/mp4")})
    assert response.status_code == 400
    assert list(video.UPLOADS.iterdir()) == []
    assert not list(video.UPLOADS.parent.glob(".*.uploading*"))


@pytest.mark.parametrize("change", [{"name": "../escape"}, {"stopFrame": 0},
                                     {"snapFrame": 12}, {"level": "unknown"}])
def test_clip_request_rejects_bad_names_windows_and_levels(client, source_video, change):
    request, _ = _clip(client, source_video)
    assert client.post("/video/clips", json=request | change).status_code == 422


def test_duplicate_clip_does_not_overwrite_calibration(client, source_video):
    request, _ = _clip(client, source_video)
    before = (video.SPEC_DIR / "play.json").read_bytes()
    assert client.post("/video/clips", json=request).status_code == 409
    assert (video.SPEC_DIR / "play.json").read_bytes() == before


def test_scan_uses_real_shot_properties_and_returns_a_pollable_job(client, source_video):
    _, uploaded = _clip(client, source_video)
    response = client.post(f"/video/{uploaded['videoId']}/scan")
    job = _finished(client, response.json()["jobId"])
    assert job["state"] == "done", job
    candidate = job["result"]["candidates"][0]
    assert candidate["startFrame"] == 0 and candidate["endFrame"] == 11
    assert candidate["endSeconds"] == .4


def test_frame_zero_and_cross_origin_calibration_headers(client, source_video, monkeypatch):
    _clip(client, source_video)
    # Starting uvicorn from apps/api must still resolve repository-relative footage.
    monkeypatch.chdir(video.REPO_ROOT / "specs")
    response = client.get("/video/clips/play/frame?f=0", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["x-frame"] == "0"
    assert response.headers["x-width"] == "320"
    assert "X-Width" in response.headers["access-control-expose-headers"]
    assert client.get("/video/clips/play/frame?f=12").status_code == 400


def test_automatic_registration_saves_the_actual_homography_protocol(client, source_video, monkeypatch):
    _clip(client, source_video)
    from gridiron_tracking.registration import vision
    h = Homography(np.eye(3))
    monkeypatch.setattr(vision, "auto_register", lambda image, **kw: AutoRegistration(
        homography=h, spec=field.NCAA, verdict="good", turf=.9, paint=3.0))
    response = client.post("/video/clips/play/register")
    assert response.status_code == 200 and response.json()["registered"] is True
    spec = ClipSpec.load("play", video.SPEC_DIR)
    assert spec.register.homography == h.H.tolist()
    assert spec.register.level == "college" and spec.register.frame == 0


def test_registration_refusal_is_a_state_with_finite_json(client, source_video, monkeypatch):
    _clip(client, source_video)
    from gridiron_tracking.registration import vision
    monkeypatch.setattr(vision, "auto_register", lambda image, **kw: AutoRegistration(
        problems=["not enough field landmarks"]))
    response = client.post("/video/clips/play/register")
    assert response.status_code == 200
    assert response.json()["registered"] is False
    assert response.json()["paint"] is None
    assert ClipSpec.load("play", video.SPEC_DIR).register.mode == "auto"


@pytest.mark.parametrize("paint,accepted", [(3.0, True), (1.1, False), (float("nan"), False)])
def test_clicked_calibration_obeys_the_paint_gate(client, source_video, monkeypatch, paint, accepted):
    _clip(client, source_video)
    from gridiron_tracking.registration import vision
    seen = []

    def score(image, homography, field_spec):
        seen.append((homography, field_spec))
        return paint

    monkeypatch.setattr(vision, "paint_alignment", score)
    points = [{"field": [x, y], "pixel": [2*x+5, 2*y+8]}
              for x, y in [(10, 5), (60, 5), (10, 45), (60, 45), (35, 25), (90, 30)]]
    response = client.post("/video/clips/play/pin", json={"points": points, "frame": 0})
    assert response.status_code == 200
    assert response.json()["registered"] is accepted
    assert seen[0][1] == field.NCAA
    assert isinstance(seen[0][0], Homography)
    spec = ClipSpec.load("play", video.SPEC_DIR)
    assert (spec.register.mode == "pinned") is accepted


def test_run_calls_current_renderer_and_exposes_frontend_artifacts(client, source_video, monkeypatch):
    _, uploaded = _clip(client, source_video)
    from gridiron_tracking import render
    observed = []

    def fake_render(spec, root, log):
        observed.append((spec, root))
        path = root / spec.name
        path.mkdir(parents=True)
        track = PlayTrack(frames=[TrackingFrame(t=0,events=["ball_snap"])],meta={"teams": {"max_players_per_team": 11},
                                "fps_in": 30, "clip": {"snap_source_frame": 0},
                                "ball": {"image_observations": {"5": {"pixel": [10, 20]}}}})
        (path / "track.json").write_text(json.dumps(track.to_json()))
        (path / "report.txt").write_text("tracking is partial\n")
        for name in ("sidebyside.mp4", "ball-preview.mp4"):
            shutil.copyfile(source_video, path / name)
        return SimpleNamespace(track=track, problems=[], stages={"render": "computed"}, seconds=.5,
                               timings={"track": .25})

    def encode(source, dest):
        shutil.copyfile(source, dest)
        return True

    monkeypatch.setattr(render, "render", fake_render)
    monkeypatch.setattr(video, "_browser_video", encode)
    response = client.post("/video/clips/play/run")
    job = _finished(client, response.json()["jobId"])
    assert job["state"] == "done", job
    assert Path(observed[0][0].video).is_absolute()
    assert observed[0][1] == video.RUNS
    result = job["result"]
    assert result["hasTrack"] and result["teams"]["max_players_per_team"] == 11
    assert result["stageSeconds"]["track"] == .25
    assert all(result["stageSeconds"][key] >= 0 for key in ("preview", "review"))
    assert client.get(result["assets"]["tracking"]).json()["sourceVideo"] == {
        "videoId": uploaded["videoId"], "startSeconds": 0, "snapSeconds": 0,
        "url": "/video/clips/play/source-preview.mp4",
    }
    for url in result["assets"].values():
        assert client.get(url).status_code == 200
    assert client.get("/video/clips/play/report").text == "tracking is partial\n"
    ranged = client.get(result["assets"]["reconstruction"], headers={"Range": "bytes=0-31"})
    assert ranged.status_code == 206 and len(ranged.content) == 32


def test_refused_run_does_not_advertise_a_stale_track(client, source_video, monkeypatch):
    _clip(client, source_video)
    from gridiron_tracking import render
    path = video.RUNS / "play"
    path.mkdir(parents=True)
    (path / "track.json").write_text("{}")
    monkeypatch.setattr(render, "render", lambda *a, **kw: SimpleNamespace(
        track=None, problems=["no registration"], stages={"register": "failed"}, seconds=.1))
    job = _finished(client, client.post("/video/clips/play/run").json()["jobId"])
    assert job["state"] == "done"
    assert job["result"]["hasTrack"] is False and job["result"]["assets"] == {}


def test_failed_analysis_is_visible_through_polling(client, source_video, monkeypatch):
    _clip(client, source_video)
    from gridiron_tracking import render

    def fail(*a, **kw):
        raise RuntimeError("model is not installed")

    monkeypatch.setattr(render, "render", fail)
    job = _finished(client, client.post("/video/clips/play/run").json()["jobId"])
    assert job["state"] == "failed" and "model is not installed" in job["error"]


def test_unknown_resources_return_404(client):
    for url in ("/video/jobs/missing", "/video/clips/missing/frame", "/video/clips/missing/track",
                "/video/clips/missing/reconstruction.mp4", "/video/uploads/*/source"):
        assert client.get(url).status_code == 404


def test_bdb_example_is_available_without_local_runs_or_models(client):
    discovery = client.get("/video").json()
    assert discovery["schema"] == "hindsight-play"
    listing = client.get(discovery["examples"]).json()["examples"]
    assert listing and listing[0]["name"] == "nfl_sf_sea"
    response = client.get(listing[0]["tracking"])
    assert response.status_code == 200
    doc = response.json()
    from api.schema import PlayDetail
    PlayDetail.model_validate(doc)
    assert doc["schemaVersion"] == 1 and "roster" not in doc
    assert len(doc["players"]) == 22
    assert doc["analysisReady"] and doc["trackingQuality"]["assisted"]
    assert doc["analysisMode"] == listing[0]["analysisMode"] == "pass"
    assert any(f["event"] == "pass_forward" for f in doc["frames"])
    rows = client.get(listing[0]["tracking"]+"/rows").json()
    assert isinstance(rows, list) and rows[0]["club"] in ("SF", "SEA")
    assert set(rows[0]) == {"gameId", "playId", "nflId", "displayName", "frameId", "frameType",
                          "time", "jerseyNumber", "club", "playDirection", "x", "y", "s", "a", "dis", "o", "dir", "event"}
    assert len([r for r in rows if r["club"] == "football"]) > 60
    csv_response = client.get(listing[0]["csv"])
    assert csv_response.status_code == 200 and csv_response.headers["content-type"].startswith("text/csv")
    metadata = client.get("/video/examples/nfl_sf_sea/tracking/metadata").json()
    assert metadata["syntheticGameId"] and metadata["syntheticPlayId"]
    assert not metadata["coordinatesMeasured"]
    assert not video.RUNS.exists(), "the example must not require analysis artifacts"


def test_bdb_metadata_can_be_supplied_at_clip_creation(client, source_video):
    uploaded = client.post("/video/uploads", files={"file": ("play.mp4", source_video.read_bytes())}, data={"autoAnalyze":"false"}).json()
    response = client.post("/video/clips", json={"videoId": uploaded["videoId"], "name": "labeled",
        "startFrame": 0, "stopFrame": 12, "gameId": 2022091200, "playId": 64,
        "playDirection": "right", "teamAClub": "DEN", "teamBClub": "SEA"})
    assert response.status_code == 200
    spec = ClipSpec.load("labeled", video.SPEC_DIR)
    assert spec.bdb["gameId"] == 2022091200
    assert spec.bdb["teamClubs"] == {"teamA": "DEN", "teamB": "SEA"}


def test_bdb_row_schema_is_discoverable_in_openapi(client):
    schema = client.get("/openapi.json").json()
    row = schema["components"]["schemas"]["BDBTrackingRow"]
    assert "frameType" in row["properties"] and "nflId" in row["properties"]
    assert "/video/clips/{name}/tracking.csv" in schema["paths"]


def _checked_track(client):
    raw = json.loads((video.EXAMPLES/"nfl_sf_sea.track.json").read_text())
    dest = video.RUNS/"checked"
    dest.mkdir(parents=True)
    (dest/"track.json").write_text(json.dumps(raw))
    return raw,dest


def test_primary_video_endpoints_share_the_replay_contract(client):
    raw,_ = _checked_track(client)
    doc = client.get("/video/clips/checked/tracking").json()
    assert doc == client.get("/video/clips/checked/track").json()
    from api.schema import PlayDetail
    PlayDetail.model_validate(doc)
    assert len(doc["players"]) == 22 and doc["analysisReady"]
    assert doc["analysisMode"] == "pass"
    assert sum("ball" in f for f in doc["frames"]) == 97
    assert doc["trackingQuality"]["analysisBallFrames"]==95
    assert all(len(f["players"])==22 for f in doc["frames"])
    assert client.get("/video/clips/checked/track/raw").json() == raw


def _without_pass(client):
    raw, path = _checked_track(client)
    raw["meta"].pop("reviewed_pass")
    raw["meta"].pop("passResult", None)
    raw["meta"].pop("automatic_pass", None)
    raw["meta"]["ball"] = {}
    for f in raw["frames"]:
        f["ball"] = None
        f["events"] = [e for e in f["events"] if not e.startswith("pass_")]
    return raw, path


@pytest.mark.parametrize("missing", ["carrier", "roster_verification"])
def test_incomplete_video_review_returns_actionable_blockers(client, missing):
    raw, path = _without_pass(client)
    if missing == "carrier":
        # The only uniquely aligned quarterback is no longer observed.
        for frame in raw["frames"]:
            frame["players"].pop("p02", None)
        expected = "carrier"
    else:
        raw["meta"]["identity"]["roleCheck"] = {"available": False}
        expected = "roster verification"
    (path/"track.json").write_text(json.dumps(raw))
    doc = client.get("/video/clips/checked/tracking").json()
    assert not doc["analysisReady"] and doc["analysisBlockers"]
    assert doc["analysisMode"] is None
    assert any(expected in reason for reason in doc["analysisBlockers"])
    response = client.post("/video/clips/checked/review")
    assert response.status_code == 422
    assert response.json()["detail"]["analysisBlockers"] == doc["analysisBlockers"]


def _assert_spatial_review_without_pass(client, doc):
    # A stable alignment supports a written space review. The hidden defenders
    # rule out a recommended target, a clear lane, or an illustrated outcome.
    assert doc["analysisReady"] and doc["analysisMode"] == "spatial"
    assert doc["analysisBlockers"] == []
    assert not doc["provenance"]["reviewedPass"] and not doc["provenance"]["automaticPass"]
    response = client.post("/video/clips/checked/review")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["analysisMode"] == "spatial" and result["reviewOnly"]
    rec = result["recommendation"]
    assert rec["decision"] == "no_clear_spatial_improvement" and rec["targetNflId"] == 0
    assert rec["evidence"]["carrier_inferred"] and rec["evidence"]["missing_defenders"] > 0
    assert rec["expected_value"] is None and rec["outcomes"] == []
    forecast = result["forecast"]
    assert not forecast.get("simulated") and not forecast.get("simulationStartFrameId")
    for play in (doc, forecast):
        assert not any(event.startswith("pass_") for f in play["frames"] for event in f.get("events", []))


def test_stable_backfield_without_a_ball_is_spatial_only(client):
    raw, path = _without_pass(client)
    (path/"track.json").write_text(json.dumps(raw))
    doc = client.get("/video/clips/checked/tracking").json()
    assert doc["trackingQuality"]["analysisBallFrames"] == 0
    _assert_spatial_review_without_pass(client, doc)


def test_saved_upload_revises_impossible_ball_guesses_without_annotation_or_raw_rewrite(client):
    raw, path = _without_pass(client)
    for i, frame in enumerate(raw["frames"]):
        frame["ball"] = {"x": 40+i*.2, "y": 20., "source": "carrier"}
    raw["frames"][10]["ball"] = {"x": 80., "y": 45., "source": "carrier"}
    (path/"track.json").write_text(json.dumps(raw))
    response = client.get("/video/clips/checked/tracking")
    assert response.status_code == 200
    doc = response.json()
    audit = doc["provenance"]["ball"]["consistency"]
    assert len(audit["rejectedObservations"]) == 1
    assert doc["frames"][10]["ball"]["dataOrigin"] == "interpolated"
    _assert_spatial_review_without_pass(client, doc)
    assert client.get("/video/clips/checked/track/raw").json() == raw
    rows = client.get("/video/clips/checked/tracking/rows").json()
    ball = next(row for row in rows if row["frameId"] == 11 and row["club"] == "football")
    # BDB retains source field direction; replay JSON may normalize it.
    assert ball["x"] == pytest.approx(42.) and ball["y"] == pytest.approx(20.)
    manifest = client.get("/video/clips/checked/tracking/metadata").json()
    assert manifest["ballSourcesByFrame"]["11"] == "interpolated"
    assert len(manifest["ballConsistency"]["rejectedObservations"]) == 1
    assert client.get("/video/clips/checked/track/raw").json() == raw


def test_pass_annotation_is_validated_before_save_and_returns_replay_json(client):
    raw,_ = _checked_track(client)
    spec = ClipSpec(name="checked",video="unused.mp4",start=1575,stop=1865,snap_frame=1672)
    spec.save(video.SPEC_DIR)
    valid = {"throwFrame":1769,"catchFrame":1780,"passerId":"p02","receiverId":"p07","centerId":"p18"}
    invalid = client.post("/video/clips/checked/pass-review",json=valid|{"receiverId":"missing"})
    assert invalid.status_code == 422
    assert not ClipSpec.load("checked",video.SPEC_DIR).reviewed_pass
    response = client.post("/video/clips/checked/pass-review",json=valid)
    assert response.status_code == 200 and response.json()["analysisReady"]
    assert ClipSpec.load("checked",video.SPEC_DIR).reviewed_pass == valid
    assert client.get("/video/clips/checked/tracking").json() == response.json()


def test_identity_update_requires_rerun_before_serving_stale_results(client):
    raw,_ = _checked_track(client)
    spec = ClipSpec(name="checked",video="unused.mp4",start=1575,stop=1865,snap_frame=1672)
    spec.save(video.SPEC_DIR)
    response = client.post("/video/clips/checked/identities",json={"fullRosterFrame":1580,"anchors":[]})
    assert response.status_code == 200 and response.json()["rerunRequired"]
    response = client.get("/video/clips/checked/tracking")
    assert response.status_code == 409 and "rerun" in response.json()["detail"]
    before = (video.SPEC_DIR / "checked.json").read_bytes()
    review = {"throwFrame":1769,"catchFrame":1780,"passerId":"p02","receiverId":"p07","centerId":"p18"}
    response = client.post("/video/clips/checked/pass-review", json=review)
    assert response.status_code == 409
    assert (video.SPEC_DIR / "checked.json").read_bytes() == before


def test_upload_defaults_to_a_pollable_automatic_job(client,source_video,monkeypatch):
    seen=[]
    def analyze(vid):
        seen.append(vid)
        video._progress("tracking","Tracking players")
        return {"videoId":vid,"plays":[],"analysisReady":False}
    monkeypatch.setattr(video,"_analyze_video",analyze)
    response=client.post("/video/uploads",files={"file":("play.mp4",source_video.read_bytes(),"video/mp4")})
    assert response.status_code==200
    body=response.json();job=_finished(client,body["analysisJobId"])
    assert job["state"]=="done" and seen==[body["videoId"]]
    assert job["progress"]["stage"]=="tracking"


def test_automatic_upload_workflow_does_not_load_manual_annotations(client,source_video,monkeypatch):
    _,uploaded=_clip(client,source_video)
    from gridiron_tracking import shots
    shot=SimpleNamespace(start_frame=0,end_frame=11,fps=30,seconds=.4,playlike=lambda:.9)
    monkeypatch.setattr(shots,"segment",lambda path:[shot])
    seen=[]
    def render(name):
        spec=ClipSpec.load(name,video.SPEC_DIR);seen.append(spec)
        return {"clip":name,"hasTrack":True,"analysisReady":True,"assets":{"tracking":f"/video/clips/{name}/tracking"}}
    monkeypatch.setattr(video,"_render_clip",render)
    response=client.post(f"/video/{uploaded['videoId']}/analyze")
    job=_finished(client,response.json()["jobId"])
    assert job["state"]=="done" and job["result"]["analysisReady"]
    spec=seen[0]
    assert spec.register.mode=="auto" and spec.register.homography is None
    assert spec.snap_frame is None and spec.track.full_roster_frame is None
    assert not spec.track.identity_anchors and not spec.reviewed_pass
    assert spec.track.identity_mode=="flow" and spec.track.backward_check and spec.track.jersey_numbers
    assert job["result"]["scanSeconds"] >= 0
    assert job["videoId"] == job["result"]["videoId"] == uploaded["videoId"]


def test_desktop_single_shot_uses_same_bounded_search_as_a_long_upload(client, source_video, monkeypatch):
    from gridiron_tracking import shots

    _, uploaded = _clip(client, source_video)
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    client.base_url = "http://127.0.0.1:8000"
    shot = SimpleNamespace(start_frame=0, end_frame=11, fps=30, seconds=.4, playlike=lambda: .9)
    monkeypatch.setattr(shots, "segment", lambda path: [shot])
    monkeypatch.setattr(video, "_render_clip", lambda name: {
        "clip": name, "hasTrack": False, "analysisReady": False, "assets": {"filmTracks": "film"}})
    jid = client.post(f"/video/{uploaded['videoId']}/analyze").json()["jobId"]
    job = _finished(client, jid)
    assert job["state"] == "done"
    play, = job["result"]["plays"]
    assert video._load_clip(play["clip"]).register.scan_frames == 0
    assert not job["result"]["analysisReady"]


def test_no_field_shot_is_a_visible_automatic_failure(client,source_video,monkeypatch):
    _,uploaded=_clip(client,source_video)
    from gridiron_tracking import shots
    monkeypatch.setattr(shots,"segment",lambda path:[])
    job=_finished(client,client.post(f"/video/{uploaded['videoId']}/analyze").json()["jobId"])
    assert job["state"]=="failed" and "no playable field shot" in job["error"]


def test_unreliable_registration_is_source_only_and_cannot_be_exported_as_yards(client, source_video):
    _clip(client, source_video)
    path = video.RUNS / "play" / "track.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"meta": {"registration": {"trustworthy": False}}, "frames": []}))
    row = client.get("/video/clips").json()["clips"][0]
    assert row["hasRawTrack"] and not row["hasTrack"] and row["problems"]
    assert client.get(row["sourceUrl"]).content == source_video.read_bytes()
    for route in ("tracking", "tracking.csv", "review"):
        response = client.post(f"/video/clips/play/{route}") if route == "review" else client.get(f"/video/clips/play/{route}")
        assert response.status_code == 422
        assert "calibration" in json.dumps(response.json()).lower()


def test_failed_job_can_be_retried_through_the_api_without_losing_its_ticket(client, source_video, monkeypatch):
    calls = []
    def analyze(vid):
        calls.append(vid)
        if len(calls) == 1:
            raise RuntimeError("temporary inference failure")
        return {"videoId": vid, "plays": []}
    monkeypatch.setattr(video, "_analyze_video", analyze)
    ticket = client.post("/video/uploads", files={"file": ("play.mp4", source_video.read_bytes())}).json()
    jid = ticket["analysisJobId"]
    assert _finished(client, jid)["state"] == "failed"
    retry = client.post(f"/video/jobs/{jid}/retry")
    assert retry.status_code == 200 and retry.json()["id"] == jid
    assert _finished(client, jid)["state"] == "done"
    assert jid in [job["id"] for job in client.get("/video/jobs").json()["jobs"]]


def test_automatic_example_is_replay_ready_with_explicit_unknown_jerseys(client):
    response=client.get("/video/examples/nfl_sf_sea_auto/tracking")
    assert response.status_code==200
    doc=response.json()
    assert doc["schemaVersion"]==1 and doc["analysisReady"]
    assert len(doc["players"])==22 and doc["trackingQuality"]["identityAutomatic"]
    ids={p["nflId"] for p in doc["players"]}
    assert all({p["nflId"] for p in f["players"]}==ids for f in doc["frames"])
    assert doc["trackingQuality"]["replayRosterStable"]
    assert not doc["trackingQuality"]["assisted"]
    assert all(not p["jerseyNumberKnown"] for p in doc["players"])
    assert doc["provenance"]["automaticPass"]["outcome"]=="unknown"
    assert not doc["provenance"]["reviewedPass"]
    assert not any("pass_outcome_caught" in f.get("events",[]) for f in doc["frames"])


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg optional outside the video server")
def test_real_browser_transcode_is_readable(source_video, tmp_path):
    import cv2
    output = tmp_path / "browser.mp4"
    assert video._browser_video(source_video, output)
    cap = cv2.VideoCapture(str(output))
    ok, image = cap.read()
    cap.release()
    assert ok and image.shape[:2] == (180, 320)


@pytest.mark.skipif(shutil.which('ffmpeg') is None,reason='FFmpeg is required for native preview normalization')
def test_native_preview_is_h264_cached_range_readable_and_snap_aligned(client,source_video):
    _,uploaded=_clip(client,source_video)
    spec=ClipSpec.load("play",video.SPEC_DIR)
    spec.start=3
    spec.snap_frame=9
    spec.save(video.SPEC_DIR)
    mapping=video._source_mapping(SimpleNamespace(meta={'clip':{'snap_source_frame':9},'fps_in':30}),'play')
    assert mapping=={'url':'/video/clips/play/source-preview.mp4','snapSeconds':.2,
                     'startSeconds':.1,'videoId':uploaded["videoId"]}
    assert mapping['startSeconds'] + mapping['snapSeconds'] == pytest.approx(9/30)
    no_snap=video._source_mapping(SimpleNamespace(meta={'clip':{'snap_source_frame':None},'fps_in':30}),'play')
    assert no_snap=={**mapping,'snapSeconds':0.}
    response=client.get(mapping['url'])
    assert response.status_code==200 and response.headers['content-type']=='video/mp4'
    path=video.RUNS/'play/source-preview.mp4';before=path.stat().st_mtime_ns
    import cv2
    cap=cv2.VideoCapture(str(path));fourcc=int(cap.get(cv2.CAP_PROP_FOURCC));ok,frame=cap.read();cap.release()
    assert ok and ''.join(chr((fourcc>>(8*i))&255) for i in range(4))in {'avc1','h264'}
    assert client.get(mapping['url'],headers={'Range':'bytes=0-31'}).status_code==206
    assert client.head(mapping['url']).status_code==200
    assert path.stat().st_mtime_ns==before
    assert not list(path.parent.glob('tmp*.mp4'))


def test_automatic_flow_selects_only_available_models_and_preserves_custom_weights(monkeypatch, tmp_path):
    monkeypatch.setattr(video, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(video, "DATA_ROOT", tmp_path)
    spec = ClipSpec(name="film", video="film.mp4")
    spec.track.identity_mode = "flow"
    video._automatic_detector(spec)
    assert spec.detect.weights == "yolo11x.pt"
    (tmp_path / "yolo11s.pt").touch()
    video._automatic_detector(spec)
    assert spec.detect.weights == "yolo11s.pt" and spec.detect.conf == .05
    spec.track.identity_mode = "sam2"
    video._automatic_detector(spec)
    assert spec.detect.weights == "yolo11x.pt" and spec.detect.conf == .25
    spec.detect.weights = "custom.pt"
    video._automatic_detector(spec)
    assert spec.detect.weights == "custom.pt"


def test_deferred_movie_cached_and_invalidated_after_edit(client, source_video, monkeypatch):
    from gridiron_tracking import preview
    _clip(client, source_video)
    folder = video.RUNS / "play"
    folder.mkdir(parents=True, exist_ok=True)
    track = folder / "track.json"
    track.write_text('{"meta":{"ball":{}}}')
    manifest = folder / "preview-plan.json"
    manifest.write_text(json.dumps({"revision":preview.revision(folder)}))
    (folder / "reconstruction.mp4").write_bytes(b"stale")
    calls = []
    def produce(directory, source, target, plan, ball_only):
        calls.append(target.name)
        target.write_bytes(track.read_bytes())
    def encode(draft, target):
        target.write_bytes(b"movie" + draft.read_bytes())
        return True
    monkeypatch.setattr(preview,"make",produce)
    monkeypatch.setattr(video,"_browser_video",encode)
    uri = "/video/clips/play/reconstruction.mp4"
    assert client.get(uri).content == b"movie"+track.read_bytes()
    assert client.get(uri, headers={"Range":"bytes=0-4"}).content == b"movie"
    assert client.get("/video/clips/play/ball-tracking.mp4").status_code == 404
    assert len(calls) == 1
    track.write_text('{"meta":{"new":true}}')
    assert client.get(uri).status_code == 409
    manifest.write_text(json.dumps({"revision":preview.revision(folder)}))
    assert client.get(uri).content == b"movie"+track.read_bytes()
    assert len(calls) == 2


def test_long_upload_claims_every_candidate_and_resumes_in_order(client,source_video,monkeypatch):
    import threading
    from gridiron_tracking import shots
    started, release = threading.Event(), threading.Event()
    _, upload = _clip(client,source_video)
    windows=[SimpleNamespace(start_frame=i*100,end_frame=i*100+89,fps=30.,seconds=3.,
                             playlike=lambda: .85) for i in range(12)]
    scans=[]; calls=[]
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    client.base_url = "http://127.0.0.1:8000"
    def segment(path):
        scans.append(path)
        return windows
    def render(name):
        calls.append(name)
        if len(calls)==1:
            started.set()
            assert release.wait(8)
        if len(calls)==2:
            video._progress("tracking", "Cancellation boundary")
        return {"clip":name, "hasTrack":True, "analysisReady":True}
    monkeypatch.setattr(shots,"segment",segment)
    monkeypatch.setattr(video,"_render_clip",render)
    jid=client.post("/video/"+upload["videoId"]+"/analyze").json()["jobId"]
    url="/video/jobs/"+jid
    try:
        assert started.wait(5)
        queue=client.get(url).json()["playQueue"]
        assert video._load_clip(queue[0]["clip"]).register.scan_frames == 0
        assert len(queue)==12 and queue[0]["state"]=="running"
        assert client.post(url+"/plays/1/next").status_code==409
        assert client.post(url+"/plays/12/next").json()["playQueue"][-1]["nextUp"]
        assert client.post(url+"/cancel").status_code==200
    finally:
        release.set()
    assert _finished(client,jid)["state"]=="cancelled"
    assert client.post(url+"/retry").status_code==200
    result=_finished(client,jid)
    assert result["state"]=="done"
    assert len(scans)==1 and len(calls)==12
    assert calls[1]==queue[-1]["clip"]
    assert [p["clip"] for p in result["result"]["plays"]]==[p["clip"] for p in queue]
    assert all(p["state"]=="ready" for p in result["playQueue"])


def test_unreliable_camera_keeps_timings_without_publishing_a_replay(client, source_video, monkeypatch):
    from gridiron_tracking import render

    clip, _ = _clip(client, source_video)
    rejected = SimpleNamespace(
        track=SimpleNamespace(meta={"registration": {"trustworthy": False}}),
        problems=["unstable camera"], stages={"track": "computed"}, seconds=2.3,
        timings={"detection": 1.4, "fieldCheck": .2})
    monkeypatch.setattr(render, "render", lambda *args, **kwargs: rejected)
    result = video._render_clip(clip["name"])
    assert not result["hasTrack"] and not result["analysisReady"] and not result["assets"]
    assert result["stageSeconds"] == rejected.timings and result["sourceUrl"].endswith("/source")


def test_image_only_follow_is_separate_from_field_track(client, source_video):
    _clip(client, source_video)
    folder = video.RUNS / "play"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "film-tracks.json"
    data = dict(mode="image", startFrame=0, stopFrame=12, fps=30, tracks=[{"samples": []}])
    path.write_text(json.dumps(data))
    entry = client.get("/video/clips").json()["clips"][0]
    assert entry["hasFilmTracks"] and not entry["hasTrack"]
    assert client.get("/video/clips/play/film-tracks").json() == data
    path.write_text(json.dumps(dict(data, startFrame=5)))
    assert client.get("/video/clips/play/film-tracks").status_code == 404


@pytest.mark.parametrize("flight", [True, False])
@pytest.mark.parametrize("warning", ["field paint alignment below 1.60x on 2/11 sampled frames",
                                     "camera motion only solved on 58% of frames"])
def test_drift_keeps_replay_but_holds_both_review_modes(client, flight, warning):
    raw, path = (_checked_track if flight else _without_pass)(client)
    raw["meta"]["render_problems"] = [warning]
    (path/"track.json").write_text(json.dumps(raw))
    doc = client.get("/video/clips/checked/tracking").json()
    assert doc["frames"] and not doc["analysisReady"] and doc["analysisMode"] is None
    assert doc["trackingQuality"]["cameraWarnings"] == [warning]
    assert any("field alignment" in blocker for blocker in doc["analysisBlockers"])
    response = client.post("/video/clips/checked/review")
    assert response.status_code == 422
    assert response.json()["detail"]["analysisBlockers"] == doc["analysisBlockers"]


def test_poll_retries_transient_queue_read_without_restarting_analysis(monkeypatch):
    import sqlite3
    from unittest.mock import Mock

    busy = sqlite3.OperationalError("disk I/O error")
    busy.sqlite_errorcode = sqlite3.SQLITE_IOERR_READ
    queue = SimpleNamespace(get=Mock(return_value={"kind": "analyze", "state": "running"}))
    monkeypatch.setattr(video, "video_jobs", lambda: queue)
    monkeypatch.setattr(video.PlayQueue, "items", Mock(side_effect=[busy, [{"number": 1}]]))
    result = video.job("same")
    assert result["state"] == "running" and result["playQueue"] == [{"number": 1}]
    assert queue.get.call_count == 2


def test_poll_reports_persistent_storage_errors_and_never_retries_writes(monkeypatch):
    import sqlite3
    from unittest.mock import Mock

    for code, status, reads in [(sqlite3.SQLITE_IOERR, 503, 3), (sqlite3.SQLITE_FULL, 507, 1)]:
        issue = sqlite3.OperationalError("local storage unavailable")
        issue.sqlite_errorcode = code
        queue = SimpleNamespace(get=Mock(side_effect=issue))
        monkeypatch.setattr(video, "video_jobs", lambda: queue)
        with pytest.raises(video.HTTPException) as failure:
            video.job("same")
        assert failure.value.status_code == status and queue.get.call_count == reads
        assert "resume" in failure.value.detail


def test_local_scoreboard_is_bound_to_the_uploaded_recording_and_window(client, source_video, monkeypatch):
    from gridiron_tracking import scoreboard

    req, upload = _clip(client, source_video)
    calls = []
    def read(path, frame, start, stop):
        calls.append((Path(path).stem, frame, start, stop))
        return {"down":3, "distance":"Goal", "frames":[2,5]}
    monkeypatch.setattr(scoreboard,"at_frame",read)
    url = f"/video/uploads/{upload['videoId']}/situation"
    for _ in range(2):
        result = client.get(url, params={"frame":5,"clip":"play"})
        assert result.status_code == 200 and result.json()["scoreboard"]["distance"] == "Goal"
    assert len(calls)==1 and calls[0][:2]==(upload["videoId"],5)
    assert client.get(url, params={"frame":10000,"clip":"play"}).status_code==422
    assert client.get(url, params={"frame":1,"clip":"other"}).status_code==404
    assert client.get("/video/uploads/unrelated/situation?frame=1").status_code==404
