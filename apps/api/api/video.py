"""Upload, select a play, calibrate the field, and consume tracking over HTTP.

Uploads start automatic analysis and return job tickets. Unsupported footage
returns its analysis blockers; optional assisted routes remain available. Metadata keeps
actual ball sightings separate from estimates and missing observations.
"""
from __future__ import annotations

import json
import hashlib
import math
import re
import shutil
import sqlite3
import subprocess
import threading
import tempfile
import time
import uuid
import os
from datetime import datetime
from functools import lru_cache
from collections import Counter
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response, JSONResponse
from pydantic import BaseModel, Field, model_validator

from .store import REPO_ROOT
from .schema import BDBTrackingRow, PlayDetail
from .jobs import JobQueue
from .play_queue import PlayQueue

router = APIRouter(prefix="/video", tags=["video"])

DATA_ROOT = Path(os.environ.get("HINDSIGHT_DATA_DIR") or REPO_ROOT / "data")
UPLOADS = DATA_ROOT / "uploads"
SPEC_DIR = DATA_ROOT / "clips" / "specs"
RUNS = DATA_ROOT / "runs"
EXAMPLES = REPO_ROOT / "docs" / "examples"

# One durable queue and one inference worker for the local installation.
_queue = None
_queue_lock = threading.Lock()
_upload_lock = threading.Lock()
_current_job = threading.local()


def video_jobs(create=True):
    global _queue
    path = RUNS / "video-jobs.sqlite3"
    with _queue_lock:
        if _queue is None or _queue.path != path or _queue.stopped.is_set():
            if not create and not path.exists():
                return None
            if _queue is not None:
                _queue.close()
            _queue = JobQueue(path, _execute_job)
        return _queue


def _execute_job(kind, payload, progress):
    _current_job.progress = progress
    try:
        if kind == "analyze":
            return _analyze_video(payload["videoId"])
        if kind == "scan":
            return _scan_video(payload["videoId"])
        if kind == "run":
            return _render_clip(payload["clip"],payload.get("spec"))
        if kind == "setup":
            from .desktop import setup_models
            return setup_models(progress)
        raise ValueError(f"unknown video job kind: {kind}")
    finally:
        _current_job.progress = None


def _tracking():
    """The tracking package, which is not installed in a bare checkout."""
    import sys

    p = str(REPO_ROOT / "packages" / "tracking")
    if p not in sys.path:
        sys.path.insert(0, p)
    import gridiron_tracking  # noqa: F401

    return gridiron_tracking


def _job(kind: str, *, video_id: str | None = None, clip: str | None = None) -> str:
    payload = {"videoId": video_id} if video_id else {"clip": clip}
    if kind=="run" and clip:
        payload["spec"]=_load_clip(clip).to_json()
    return video_jobs().enqueue(kind, payload, video_id=video_id)


def _progress(stage, message):
    callback = getattr(_current_job, "progress", None)
    if callback:
        callback(stage, message)


# ------------------------------------------------------------------- models

class Candidate(BaseModel):
    startFrame: int
    endFrame: int
    startSeconds: float
    endSeconds: float
    seconds: float
    playlike: float = Field(description="0-1, how much this looks like a wide shot of live play")
    turf: float
    motion: float


class ClipRequest(BaseModel):
    identity: Literal["flow", "sam2"] = "flow"
    videoId: str = Field(pattern=r"^[a-f0-9]{12}$")
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
    startFrame: int = Field(ge=0)
    stopFrame: int = Field(gt=0, description="Exclusive source-frame boundary")
    snapFrame: Optional[int] = Field(default=None, ge=0)
    fullRosterFrame: Optional[int] = Field(default=None, ge=0, description="Inspected frame containing exactly 11 athletes per team")
    title: str = ""
    level: Literal["nfl", "college", "high_school"] = "college"
    gameId: Optional[int] = Field(default=None, gt=0)
    playId: Optional[int] = Field(default=None, gt=0)
    playDirection: Optional[Literal["left", "right"]] = None
    teamAClub: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2,3}$")
    teamBClub: Optional[str] = Field(default=None, pattern=r"^[A-Z]{2,3}$")
    startTime: Optional[datetime] = Field(default=None, description="Known timestamp of first exported frame")

    @model_validator(mode="after")
    def valid_window(self):
        if self.stopFrame <= self.startFrame:
            raise ValueError("stopFrame must be greater than startFrame")
        if self.snapFrame is not None and not self.startFrame <= self.snapFrame < self.stopFrame:
            raise ValueError("snapFrame must be inside the clip window")
        if self.fullRosterFrame is not None and not self.startFrame <= self.fullRosterFrame < self.stopFrame:
            raise ValueError("fullRosterFrame must be inside the clip window")
        if self.teamAClub is not None and self.teamAClub == self.teamBClub:
            raise ValueError("the two teams must have different club labels")
        return self


class Point(BaseModel):
    field: tuple[float, float] = Field(description="yards: x downfield 0-120, y across 0-53.3")
    pixel: tuple[float, float]


class PinRequest(BaseModel):
    points: list[Point]
    frame: Optional[int] = Field(default=None, ge=0)


class PassReviewRequest(BaseModel):
    throwFrame: int = Field(ge=0)
    catchFrame: int = Field(ge=0)
    passerId: str
    receiverId: str
    centerId: Optional[str] = None

    @model_validator(mode="after")
    def ordered(self):
        if self.catchFrame <= self.throwFrame:
            raise ValueError("catchFrame must follow throwFrame")
        return self


class IdentityAnchor(BaseModel):
    frame: int = Field(ge=0)
    playerId: str
    field: tuple[float,float]


class IdentityReviewRequest(BaseModel):
    fullRosterFrame: int = Field(ge=0)
    anchors: list[IdentityAnchor] = Field(default_factory=list)


def _name(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name):
        raise HTTPException(400, "invalid clip name")
    return name


def _load_clip(name: str):
    _tracking()
    from gridiron_tracking.clips import ClipSpec

    _name(name)
    path = SPEC_DIR / f"{name}.json"
    if not path.is_file():
        raise HTTPException(404, f"no clip {name}")
    return ClipSpec.from_json(json.loads(path.read_text()))


def _source_path(spec) -> Path:
    path = Path(spec.video)
    return path if path.is_absolute() else REPO_ROOT / path


def _resource_path(path):
    try:return str(path.relative_to(REPO_ROOT))
    except ValueError:return str(path)


def _reference_frame(spec) -> int:
    if spec.register.frame is not None:
        return spec.register.frame
    return spec.snap_frame if spec.snap_frame is not None else spec.start


def _finite(value):
    return round(float(value), 3) if math.isfinite(value) else None


@router.get("", summary="Video API discovery and Big Data Bowl output links")
def discover():
    return {"schema": "hindsight-play", "schemaVersion": 1, "docs": "/docs", "examples": "/video/examples",
            "uploads": "/video/uploads", "clips": "/video/clips",
            "trackingJson": "/video/clips/{name}/tracking",
            "trackingCsv": "/video/clips/{name}/tracking.csv"}


@router.get("/examples", summary="Checked tracking examples available without running models")
def examples():
    return {"examples": [{"name": p.name.removesuffix(".track.json"),
                          **_review_summary(p.name.removesuffix('.track.json'), example=True),
                          "tracking": f"/video/examples/{p.name.removesuffix('.track.json')}/tracking",
                          "csv": f"/video/examples/{p.name.removesuffix('.track.json')}/tracking.csv"}
                         for p in sorted(EXAMPLES.glob("*.track.json"))]}


def _example_track(name):
    _name(name)
    path = EXAMPLES / f"{name}.track.json"
    if not path.is_file():
        raise HTTPException(404, f"no example {name}")
    _tracking()
    from gridiron_tracking.contract import PlayTrack
    return PlayTrack.from_json(json.loads(path.read_text()))


def _example_data(name):
    _tracking()
    from gridiron_tracking import bdb
    from gridiron_tracking.ball import revise_play
    track = _example_track(name)
    revise_play(track)
    return bdb.convert(track)


@router.get("/examples/{name}/tracking", response_model=PlayDetail,
            summary="Example in the same Hindsight play JSON as /plays/{id}")
def example_tracking(name: str):
    return JSONResponse(_public_play(name, example=True))


@router.get("/examples/{name}/tracking/rows", response_model=list[BDBTrackingRow],
            summary="Optional example Big Data Bowl rows")
def example_rows(name: str):
    return _example_data(name)[0]


@router.get("/examples/{name}/tracking.csv", summary="Example Big Data Bowl 2025 tracking CSV")
def example_csv(name: str):
    _tracking()
    from gridiron_tracking import bdb
    return Response(bdb.to_csv(_example_data(name)[0]), media_type="text/csv")


@router.get("/examples/{name}/tracking/metadata", summary="Example observation and identifier provenance")
def example_metadata(name: str):
    return _example_data(name)[1]


# ------------------------------------------------------------------ uploads

def _reuse_upload(staged: Path, dest: Path) -> Path:
    # Serialize publication and deduplication of closed, validated files without
    # holding up job polling while large files are hashed.
    with _upload_lock:
        # Identical footage reuses its existing source and content-keyed inference
        # caches. Prefer the latest copy, including an interrupted analysis run.
        same_size = [p for p in UPLOADS.iterdir() if p.is_file()
                     and re.fullmatch(r"[a-f0-9]{12}", p.stem)
                     and p.stat().st_size == staged.stat().st_size]
        if same_size:
            with staged.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").digest()
            for candidate in sorted(same_size, key=lambda p: p.stat().st_mtime_ns, reverse=True):
                with candidate.open("rb") as stream:
                    match = hashlib.file_digest(stream, "sha256").digest() == digest
                if match:
                    return candidate
        staged.replace(dest)
        return dest


@router.post("/uploads", summary="Upload footage")
def upload(file: UploadFile = File(...), autoAnalyze: bool = Form(True)) -> dict:
    import cv2

    UPLOADS.mkdir(parents=True, exist_ok=True)
    suffix = Path(file.filename or "clip.mp4").suffix or ".mp4"
    vid = uuid.uuid4().hex[:12]
    dest = UPLOADS / f"{vid}{suffix}"
    # Keep unvalidated writes outside the published upload namespace. Only the
    # atomic publication below makes them visible to listing/source/deduplication.
    staged = UPLOADS.parent / f".{vid}.uploading{suffix}"
    try:
        with staged.open("xb") as out:
            shutil.copyfileobj(file.file, out)
        cap = cv2.VideoCapture(str(staged))
        try:
            if not cap.isOpened():
                raise HTTPException(400, "the uploaded file is not a readable video")
            fps = float(cap.get(cv2.CAP_PROP_FPS))
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        finally:
            cap.release()
        dest = _reuse_upload(staged, dest)
    finally:
        staged.unlink(missing_ok=True)
    vid = dest.stem
    _tracking()
    from gridiron_tracking.storage import atomic_json
    label_path = UPLOADS.parent / "upload-metadata" / f"{vid}.json"
    with _upload_lock:
        if not label_path.is_file():
            filename = Path((file.filename or dest.name).replace("\\", "/")).name
            atomic_json(label_path, {"filename": filename})
    result = {"videoId": vid, "filename": file.filename,
            "bytes": dest.stat().st_size, "path": _resource_path(dest),
            "sourceUrl": f"/video/uploads/{vid}/source",
            "media": {"fps": _finite(fps), "frameCount": count,
                      "width": width, "height": height,
                      "seconds": _finite(count / fps) if fps > 0 else None}}
    if autoAnalyze:
        result["analysisJobId"]=_job("analyze", video_id=vid)
    return result


def _upload_filename(video_id):
    if re.fullmatch(r"[a-f0-9]{12}", video_id):
        try:
            label = json.loads((UPLOADS.parent / "upload-metadata" / f"{video_id}.json").read_text())
            if isinstance(label.get("filename"), str):
                return label["filename"]
        except (OSError, ValueError, AttributeError):
            pass
    return ""


@router.get("/uploads", summary="Footage already uploaded")
def uploads() -> dict:
    UPLOADS.mkdir(parents=True, exist_ok=True)
    return {"videos": [{"videoId": p.stem, "bytes": p.stat().st_size,
                        "filename": _upload_filename(p.stem) or p.name,
                        "sourceUrl": f"/video/uploads/{p.stem}/source"}
                       for p in sorted(UPLOADS.iterdir()) if p.is_file() and re.fullmatch(r"[a-f0-9]{12}", p.stem)]}


def _video_path(video_id: str) -> Path:
    if not re.fullmatch(r"[a-f0-9]{12}", video_id):
        raise HTTPException(404, "no such upload")
    hits = list(UPLOADS.glob(f"{video_id}.*")) if UPLOADS.exists() else []
    if not hits:
        raise HTTPException(404, f"no upload {video_id}")
    return hits[0]


@router.get("/uploads/{video_id}/source", summary="Play the uploaded source footage")
def source(video_id: str):
    return FileResponse(_video_path(video_id))


@lru_cache(maxsize=96)
def _scoreboard_at(path, version, frame, start, stop):
    from gridiron_tracking.scoreboard import at_frame
    return at_frame(path, frame, start, stop)


@router.get("/uploads/{video_id}/situation", summary="Read the local scoreboard at an original recording frame")
def upload_situation(video_id: str, frame: int, clip: str | None = None):
    _tracking()
    source = _video_path(video_id)
    start, stop = 0, None
    if clip:
        spec = _load_clip(clip)
        start, stop = spec.start, spec.stop
        if (_source_path(spec).resolve() != source.resolve() or frame < start or
                (stop is not None and frame >= stop)):
            raise HTTPException(422, "The frame is outside this clip.")
    try:
        score = _scoreboard_at(str(source), source.stat().st_mtime_ns, frame, start, stop)
    except (ValueError, OSError, RuntimeError, IndexError):
        score = {}
    return {"scanned": True, "scoreboard": score}


@router.post("/{video_id}/analyze",summary="Automatically select plays, calibrate, track identities, ball and events")
def analyze(video_id: str):
    _video_path(video_id)
    return {"videoId":video_id,"jobId":_job("analyze", video_id=video_id)}


def _automatic_detector(spec):
    """Only choose installed weights. Keep explicit custom detectors intact."""
    if Path(spec.detect.weights).name not in ("yolo11x.pt", "yolo11s.pt"):
        return
    if spec.track.identity_mode != "flow":
        spec.detect.weights = "yolo11x.pt"
        spec.detect.conf = .25
        return
    small = "yolo11s.pt"
    if any((root / small).is_file() for root in (DATA_ROOT / "models", REPO_ROOT / "data/models", REPO_ROOT)):
        spec.detect.weights = small
        # Retain weak proposals for the two-sided short-gap check only.
        spec.detect.conf = .05
    else:
        spec.detect.weights = "yolo11x.pt"
        spec.detect.conf = .10


def _short_upload_spec(path, count):
    """Only speculate on the same bundled fast detector used by _render_clip."""
    from gridiron_tracking.clips import ClipSpec
    spec = ClipSpec(name="scan", video=str(path), start=0, stop=count)
    spec.register.mode = "auto"
    spec.register.scan_frames = 0
    spec.track.identity_mode = "flow"
    _automatic_detector(spec)
    if spec.detect.weights == "yolo11s.pt":
        for base in (DATA_ROOT, REPO_ROOT / "data"):
            weights = base / "models" / spec.detect.weights
            if weights.is_file():
                spec.detect.weights = str(weights)
                return spec


def _analyze_video(video_id):
    _tracking()
    from gridiron_tracking.video import upload_decode
    with upload_decode(_short_upload_spec):
        return _analyze_upload(video_id)


def _analyze_upload(video_id):
    started = time.perf_counter()
    from gridiron_tracking import shots
    from gridiron_tracking.clips import ClipSpec
    path=_video_path(video_id)
    ticket = getattr(getattr(_current_job, "progress", None), "ticket", None)
    queue = PlayQueue(video_jobs(), ticket) if ticket else None
    items = queue.items() if queue else []
    if items:
        queue.resume()
    else:
        _progress("scan","Finding field shots")
        candidates = [s for s in shots.segment(str(path)) if s.playlike() >= .45]
        if not candidates:
            raise ValueError("no playable field shot found automatically")
        windows = []
        # Older releases numbered the ten highest scoring shots in time
        # order. Match by exact source window before allocating any new ID.
        reserved = {}
        for saved in SPEC_DIR.glob(f"upload_{video_id}_*.json"):
            previous = _load_clip(saved.stem)
            reserved[(previous.start, previous.stop)] = saved.stem
        used = set(reserved.values())
        serial = 0
        candidates.sort(key=lambda s:s.start_frame)
        for shot in candidates:
            start,stop = shots.play_window(path,shot)
            name = reserved.get((start,stop))
            if name is None:
                while True:
                    serial += 1
                    name = f"upload_{video_id}_{serial:02d}"
                    if name not in used:
                        break
            windows.append((name,start,stop,shot.fps))
        if queue:
            # Start with a clear wide view. A close-up may fill the bottom
            # strip with grass but has few usable markings across the picture.
            # Keep chronological clip IDs, and allow a coach to override.
            first = max(range(len(candidates)), key=lambda i: (
                getattr(candidates[i], "grid", 0.) - getattr(candidates[i], "blob", 0.)))
            queue.initialize(windows, first + 1)
        items = windows
    scan_seconds = round(time.perf_counter()-started, 3)
    plays=[]
    plain = iter(enumerate(items, 1))
    while True:
        _progress("tracking", "Checking the next play")
        if queue:
            row = queue.claim()
            if not row:
                break
            number, name, start, stop = row
        else:
            entry = next(plain, None)
            if entry is None:
                break
            number,(name,start,stop,_) = entry
        i = number - 1
        spec=ClipSpec(name=name,video=str(path),
            start=start,stop=stop,
            title=f"Uploaded play {i+1}")
        spec.register.mode="auto"
        # A lone shot can be just as obstructed as a cut in a long broadcast.
        # Bound automatic desktop uploads to paint and OCR for every length.
        # The explicit reanalysis action still enables deeper model reads.
        if os.environ.get("HINDSIGHT_DESKTOP") == "1":
            spec.register.scan_frames = 0
        spec.out_fps=30
        spec.track.identity_mode="flow"
        _automatic_detector(spec)
        spec.track.pre_teams=True;spec.track.team_cost=.8
        spec.track.ball=False;spec.track.ball_motion=True;spec.track.carrier=True
        spec.track.carrier_weights="packages/tracking/models/carrier.joblib"
        # No snap, inspected formation, identity correction or pass label is read
        # from an earlier assisted clip. Every inference starts from this footage.
        spec.save(SPEC_DIR)
        _progress("tracking",f"Analyzing play {number} of {len(items)}")
        try:
            play = _render_clip(name)
        except Exception as e:
            play = {"clip":name,"hasTrack":False,"analysisReady":False, "sourceUrl": f"/video/clips/{name}/source",
                "problems":[f"{type(e).__name__}: {e}"]}
        if queue:
            queue.finish(number, play)
        else:
            plays.append(play)
    if queue:
        plays = queue.results()
    _progress("done","Automatic analysis completed")
    return {"videoId":video_id,"plays":plays, "scanSeconds":scan_seconds,
        "analysisReady":any(p.get("analysisReady") for p in plays)}


# --------------------------------------------------------------------- scan

@router.post("/{video_id}/scan", summary="Find the parts of the footage that look like plays")
def scan(video_id: str) -> dict:
    _video_path(video_id)
    return {"jobId": _job("scan", video_id=video_id)}


def _scan_video(video_id):
    _tracking()
    from gridiron_tracking import shots as shotsmod
    found = shotsmod.segment(str(_video_path(video_id)))
    out = [Candidate(startFrame=s.start_frame, endFrame=s.end_frame,
        startSeconds=round(s.start_t, 2), endSeconds=round((s.end_frame + 1) / s.fps, 2),
        seconds=round(s.seconds, 2), playlike=round(s.playlike(), 3),
        turf=round(s.turf, 3), motion=round(s.motion, 4)).model_dump() for s in found]
    out.sort(key=lambda candidate: -candidate["playlike"])
    return {"videoId": video_id, "shots": len(found), "candidates": out}


@router.get("/jobs", summary="Recent durable video-analysis jobs")
def jobs(limit: int = 50) -> dict:
    return {"jobs": video_jobs().list(max(1, min(limit, 100)))}


@router.get("/jobs/{job_id}", summary="Analysis progress and saved result")
def job(job_id: str) -> dict:
    # A progress poll can land on a transient SQLite I/O failure even as
    # the worker continues. Retry only these reads, never the job or upload.
    queue = video_jobs()
    for attempt in range(3):
        try:
            result = queue.get(job_id)
            if result is None:
                raise HTTPException(404, f"no job {job_id}")
            if result["kind"] == "analyze":
                result["playQueue"] = PlayQueue(queue, job_id).items()
            return result
        except sqlite3.OperationalError as error:
            code = getattr(error, "sqlite_errorcode", 0) & 0xff
            if code not in (sqlite3.SQLITE_IOERR, sqlite3.SQLITE_FULL):
                raise
            if attempt == 2 or code == sqlite3.SQLITE_FULL:
                raise HTTPException(507 if code == sqlite3.SQLITE_FULL else 503,
                    "Cannot read local progress. Check available disk space, then resume the saved analysis.") from error
            time.sleep(.1 * (attempt+1))


@router.post("/jobs/{job_id}/plays/{number}/next", summary="Process a selected waiting play after the current play")
def prioritize_play(job_id: str, number: int):
    queue = PlayQueue(video_jobs(), job_id)
    if not queue.prioritize(number):
        raise HTTPException(409, "That play is no longer waiting")
    return {"playQueue": queue.items()}


@router.post("/jobs/{job_id}/retry", summary="Retry a failed/cancelled analysis using valid caches")
def retry_job(job_id: str) -> dict:
    try:
        return video_jobs().retry(job_id)
    except KeyError:
        raise HTTPException(404, f"no job {job_id}") from None


@router.post("/jobs/{job_id}/cancel", summary="Cancel queued work or stop analysis at its next checkpoint")
def cancel_job(job_id: str) -> dict:
    try:
        return video_jobs().cancel(job_id)
    except KeyError:
        raise HTTPException(404, f"no job {job_id}") from None


# -------------------------------------------------------------------- clips

@router.post("/clips", summary="Name a window of footage as a clip")
def make_clip(req: ClipRequest) -> dict:
    _tracking()
    from gridiron_tracking.clips import ClipSpec

    path = _video_path(req.videoId)
    if (SPEC_DIR / f"{req.name}.json").exists():
        raise HTTPException(409, f"clip {req.name} already exists")
    spec = ClipSpec(name=req.name, video=_resource_path(path),
                    start=req.startFrame, stop=req.stopFrame,
                    snap_frame=req.snapFrame, title=req.title)
    spec.register.level = req.level
    spec.track.pre_teams = True
    spec.track.team_cost = .8
    spec.track.ball = False
    spec.track.ball_motion = True
    spec.track.carrier = False
    spec.track.full_roster_frame = req.fullRosterFrame
    spec.track.identity_mode = req.identity if req.fullRosterFrame is None else "legacy"
    spec.bdb = {key: value for key, value in {
        "gameId": req.gameId, "playId": req.playId, "playDirection": req.playDirection,
        "startTime": req.startTime.isoformat() if req.startTime else None,
    }.items() if value is not None}
    clubs = {key: value for key, value in {"teamA": req.teamAClub, "teamB": req.teamBClub}.items() if value}
    if clubs:
        spec.bdb["teamClubs"] = clubs
    written = spec.save(SPEC_DIR)
    return {"clip": req.name, "spec": _resource_path(written),
            "registered": False,
            "next": f"POST /video/clips/{req.name}/register"}


@router.get("/clips", summary="Clips that exist")
def clips() -> dict:
    _tracking()
    from gridiron_tracking.clips import ClipSpec, available

    out = []
    for name in available(SPEC_DIR):
        spec = ClipSpec.load(name, SPEC_DIR)
        path = RUNS / name / "track.json"
        status = _track_status(str(path), path.stat().st_mtime_ns, path.stat().st_size) if path.is_file() else {"available": False, "problems": []}
        source = _source_path(spec)
        filename = _upload_filename(source.stem) if source.parent.resolve() == UPLOADS.resolve() else ""
        title = spec.title or name
        display_title = f"{filename} · {title.replace('Uploaded play', 'Play')}" if filename and spec.title else filename or title
        film = None if status["available"] else _film_tracks(spec)
        untracked = {"analysisReady": False}
        if film and "scoreboard" in film:
            untracked["filmRead"] = {"scanned": True, "scoreboard": film["scoreboard"],
                                     "reason": "Image tracks alone cannot measure field movement."}
        out.append({"clip": name, "title": spec.title, "displayTitle": display_title, "sourceFilename": filename,
                    "sourceVideoId": source.stem if source.parent.resolve() == UPLOADS.resolve() else "",
                    "registered": spec.register.mode == "pinned",
                    "window": [spec.start, spec.stop],
                    "hasTrack": status["available"], "hasRawTrack": path.is_file(),
                    "hasFilmTracks": bool(film),
                    **(_review_summary(name) if status["available"] else untracked),
                    "problems": status["problems"], "sourceUrl": f"/video/clips/{name}/source"})
    return {"clips": out}


def _film_tracks(spec):
    file = RUNS / spec.name / "film-tracks.json"
    if not file.is_file():
        return None
    try:
        doc = json.loads(file.read_text())
        if (doc.get("mode") == "image" and doc.get("tracks")
                and doc.get("startFrame") == spec.start
                and (spec.stop is None or doc.get("stopFrame") == spec.stop)):
            return doc
    except (OSError, ValueError, AttributeError):
        pass
    return None


@router.get("/clips/{name}/film-tracks", summary="Person tracks in original film coordinates")
def film_tracks(name: str):
    doc = _film_tracks(_load_clip(name))
    if not doc:
        raise HTTPException(404, "No image tracks for this clip")
    return doc


@lru_cache(maxsize=128)
def _track_status(path, modified, size):
    try:
        data = json.loads(Path(path).read_text())
        meta = data.get("meta", {}) if isinstance(data, dict) else None
        if not isinstance(meta, dict) or not isinstance(meta.get("registration", {}), dict):
            raise ValueError("invalid tracking metadata")
    except (OSError, ValueError, TypeError):
        return {"available": False, "problems": ["Tracking output is unreadable; retry analysis."]}
    invalid = meta.get("registration", {}).get("trustworthy") is False
    problems = ["Field calibration is unreliable; yard-coordinate replay is unavailable."] if invalid else _roster_problems(data)
    return {"available": not problems, "problems": problems}


def _roster_problems(raw):
    roster = raw.get("roster", {})
    if not isinstance(roster, dict) or any(not isinstance(p, dict) for p in roster.values()):
        return ["Tracking roster is unreadable; retry analysis."]
    teams = Counter(p.get("team") for p in roster.values() if p.get("team") not in (None,"unknown","?"))
    if len(roster)>22 or any(count>11 for count in teams.values()):
        return ["This older track contains fragmented player identities. Reanalyze it to create a fixed roster of at most 11 players per team."]
    return []


_recent_summary = None


def _file_version(file):
    st = file.stat()
    return str(file), st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _review_summary(name, example=False):
    path=EXAMPLES/f"{name}.track.json" if example else RUNS/name/"track.json"
    spec=SPEC_DIR/f"{name}.json"
    try:
        motion_model=REPO_ROOT/"packages/counterfactual/models/short_motion.joblib"
        key = (_file_version(path), _file_version(spec) if spec.is_file() else None,
               _file_version(motion_model) if motion_model.is_file() else None)
        # During the handoff the library and player both fetch the clip.
        # Use the immutable summary from this exact encoded track revision.
        snapshot = _recent_summary
        if not example and snapshot and snapshot[:2] == (name,key):
            return dict(snapshot[2])
        return _cached_review_summary(name,example,key)
    except OSError:
        return {"analysisReady":False,"analysisBlockers":["Tracking output is unavailable; retry analysis."]}


@lru_cache(maxsize=128)
def _cached_review_summary(name,example,version):
    _tracking()
    try:
        if example:
            from gridiron_tracking.video_play import prepared
            out, report = prepared(_example_track(name))
        else:
            out, report = _prepared(name)
        return _summary_for_play(out, report)
    except (ValueError, HTTPException) as error:
        return {"analysisReady":False,"analysisBlockers":[str(error)]}


def _summary_for_play(out, report):
    try:
        mode, reason = _review_mode(out, report)
        ready = mode is not None
        blockers = [] if ready else [*report.blockers, *([reason] if reason else [])]
        return {"filmRead": out.meta.get("filmRead"), "analysisReady": ready, "analysisMode":mode, "analysisBlockers":blockers,
                "analysisNote":("Spatial review uses short movement forecasts and does not predict defensive reactions or outcomes."
                                if mode=="spatial" else None),
                "rosterSize":len(out.roster), "perTeam":dict(Counter(p.team for p in out.roster.values()))}
    except (ValueError, HTTPException) as error:
        return {"analysisReady":False,"analysisBlockers":[str(error)]}


@router.get("/clips/{name}/source", summary="Source footage for a clip, including failed field calibration")
def clip_source(name: str):
    return FileResponse(_source_path(_load_clip(name)))


_preview_locks = {}
_preview_guard = threading.Lock()


@router.head("/clips/{name}/source-preview.mp4",include_in_schema=False)
@router.get("/clips/{name}/source-preview.mp4",summary="Cached H.264 source window for native and browser playback")
def source_preview(name: str):
    spec=_load_clip(name);source=_source_path(spec)
    if not source.is_file():raise HTTPException(404,"Source footage is unavailable")
    stat=source.stat();recipe={"source":str(source.resolve()),"size":stat.st_size,"modified":stat.st_mtime_ns,
        "start":spec.start,"stop":spec.stop,"version":1}
    directory=RUNS/name;directory.mkdir(parents=True,exist_ok=True)
    target=directory/"source-preview.mp4";metadata=directory/"source-preview.json"
    with _preview_guard:lock=_preview_locks.setdefault(str(target),threading.Lock())
    with lock:
        try:
            if target.is_file() and target.stat().st_size and json.loads(metadata.read_text())==recipe:
                return FileResponse(target,media_type="video/mp4")
        except (OSError,ValueError):pass
        ffmpeg=shutil.which("ffmpeg")
        if ffmpeg is None:return FileResponse(source)
        from gridiron_tracking.video import VideoSource
        from gridiron_tracking.storage import atomic_json
        with VideoSource(source) as video:info=video.info
        stop=spec.stop if spec.stop is not None else info.n_frames
        seconds=(stop-spec.start)/info.fps
        if seconds<=0:raise HTTPException(422,"Source window is empty")
        pending=None
        try:
            with tempfile.NamedTemporaryFile(dir=directory,suffix=".mp4",delete=False) as file:pending=Path(file.name)
            subprocess.run([ffmpeg,"-hide_banner","-loglevel","error","-y","-ss",str(spec.start/info.fps),
                "-i",str(source),"-t",str(seconds),"-map","0:v:0","-an","-c:v","libx264","-preset","veryfast",
                "-crf","21","-threads","2","-vf","pad=ceil(iw/2)*2:ceil(ih/2)*2","-pix_fmt","yuv420p","-movflags","+faststart",str(pending)],
                check=True,timeout=120,capture_output=True)
            pending.replace(target);atomic_json(metadata,recipe)
        except (subprocess.SubprocessError,OSError):
            # A browser may support the original codec even when native playback cannot.
            return FileResponse(source)
        finally:
            if pending is not None:pending.unlink(missing_ok=True)
    return FileResponse(target,media_type="video/mp4")


@router.get("/clips/{name}/frame", summary="A frame, to click field points on")
def frame(name: str, f: Optional[int] = None):
    _tracking()
    import cv2

    spec = _load_clip(name)
    want = f if f is not None else _reference_frame(spec)
    if want < spec.start or (spec.stop is not None and want >= spec.stop):
        raise HTTPException(400, "frame is outside the clip window")
    cap = cv2.VideoCapture(str(_source_path(spec)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, want)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise HTTPException(404, f"frame {want} could not be read from {spec.video}")
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return Response(content=buf.tobytes(), media_type="image/jpeg",
                    headers={"X-Frame": str(want),
                             "X-Width": str(img.shape[1]), "X-Height": str(img.shape[0])})


# ------------------------------------------------------------- registration

@router.post("/clips/{name}/register", summary="Try to find the field automatically")
def register_auto(name: str) -> dict:
    """Ask the vision model. A refusal is a state, not an error.

    Measured over this repository's nine clips this succeeds about one time in
    seven, so the interesting branch is the other one: ``registered: false`` comes
    back with the reasons, and the caller finishes the job by clicking points.
    """
    _tracking()
    import cv2

    from gridiron_tracking.registration import vision

    spec = _load_clip(name)
    want = _reference_frame(spec)
    cap = cv2.VideoCapture(str(_source_path(spec)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, want)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise HTTPException(400, f"frame {want} could not be read")

    res = vision.auto_register(img, **({"model": spec.register.model} if spec.register.model else {}))
    if not res.ok or not math.isfinite(res.paint) or res.paint < spec.register.min_paint:
        return {"clip": name, "registered": False, "frame": want,
                "verdict": res.verdict, "problems": res.problems, "notes": res.notes,
                "correspondences": len(res.correspondences),
                "turf": _finite(res.turf),
                "paint": _finite(res.paint),
                "next": (f"POST /video/clips/{name}/pin with 4-6 points, far apart: "
                         f"both sidelines and yard lines well down the field. "
                         f"GET /video/clips/{name}/frame for the picture.")}

    spec.register.mode = "pinned"
    spec.register.frame = want
    spec.register.homography = res.homography.H.tolist()
    spec.register.level = {"NFL": "nfl", "NCAA": "college", "NFHS": "high_school"}[res.spec.name]
    spec.save(SPEC_DIR)
    return {"clip": name, "registered": True, "frame": want, "verdict": res.verdict,
            "turf": _finite(res.turf), "paint": _finite(res.paint),
            "next": f"POST /video/clips/{name}/run"}


@router.post("/clips/{name}/pin", summary="Register from clicked field points")
def pin(name: str, req: PinRequest) -> dict:
    """Four to six points, and the paint decides whether they are good enough.

    Scored the same way as the automatic fit and written only if it clears the bar,
    because every other measure of a homography is a round trip through the same
    map: a fit that is wrong by a factor of two agrees with itself perfectly.
    """
    _tracking()
    import cv2
    import numpy as np

    from gridiron_tracking.registration.homography import Homography
    from gridiron_tracking.registration.vision import paint_alignment, spec_for

    spec = _load_clip(name)
    if len(req.points) < 4:
        raise HTTPException(400, f"{len(req.points)} points; a homography needs at "
                                 f"least 4, and 6 well-spread ones is the number "
                                 f"that behaves")

    field_xy = np.array([p.field for p in req.points], float)
    image_xy = np.array([p.pixel for p in req.points], float)
    if len({tuple(r) for r in field_xy}) != len(field_xy):
        raise HTTPException(400, "two points name the same place on the field")

    try:
        h = Homography.fit(field_xy, image_xy)
    except (ValueError, np.linalg.LinAlgError) as e:
        raise HTTPException(400, f"field points do not define a homography: {e}") from e
    want = req.frame if req.frame is not None else _reference_frame(spec)
    if want < spec.start or (spec.stop is not None and want >= spec.stop):
        raise HTTPException(400, "frame is outside the clip window")
    cap = cv2.VideoCapture(str(_source_path(spec)))
    cap.set(cv2.CAP_PROP_POS_FRAMES, want)
    ok, img = cap.read()
    cap.release()
    if not ok:
        raise HTTPException(400, f"frame {want} could not be read")

    field_spec = spec_for(spec.register.level or "college")
    paint = float(paint_alignment(img, h, field_spec))
    good = math.isfinite(paint) and paint >= spec.register.min_paint
    if good:
        spec.register.mode = "pinned"
        spec.register.frame = want
        spec.register.homography = h.H.tolist()
        spec.save(SPEC_DIR)
    return {"clip": name, "registered": good, "frame": want,
            "paintAlignment": _finite(paint), "bar": spec.register.min_paint,
            "why": ("the drawn yard lines find this much more paint than empty turf; "
                    f"below {spec.register.min_paint:g} the fit is "
                    "not written"),
            "next": (f"POST /video/clips/{name}/run" if good else
                     "click again, further apart: opposite sidelines, and yard "
                     "lines well down the field")}


# ----------------------------------------------------------------- the data

@router.post("/clips/{name}/run", summary="Turn the clip into tracking data")
def run(name: str) -> dict:
    _tracking()
    _load_clip(name)
    return {"jobId": _job("run", clip=name), "clip": name}


@router.post("/clips/{name}/reanalyze", summary="Rebuild a clip automatically with a fixed football roster")
def reanalyze(name: str, identity: Literal["flow", "sam2"] = "flow"):
    spec = _load_clip(name)
    if spec.register.scan_frames == 0:
        spec.register.scan_frames = type(spec.register)().scan_frames
    spec.register.mode = "auto"; spec.register.homography = None; spec.register.frame = None
    spec.snap_frame = None; spec.reviewed_pass = {}
    spec.track.identity_mode = identity; spec.track.full_roster_frame = None; spec.track.identity_anchors = []
    _automatic_detector(spec)
    spec.track.max_team_players = 11; spec.track.pre_teams = True
    spec.track.ball = False; spec.track.ball_motion = True; spec.track.carrier = True
    spec.track.carrier_weights = "packages/tracking/models/carrier.joblib"
    spec.save(SPEC_DIR)
    return {"jobId":_job("run",clip=name),"clip":name}


def _render_clip(name, spec_snapshot=None):
    from gridiron_tracking import render as rendermod
    from gridiron_tracking.clips import ClipSpec
    spec = ClipSpec.from_json(spec_snapshot) if spec_snapshot else _load_clip(name)
    spec.video = str(_source_path(spec))
    for obj, key in ((spec.detect, "weights"), (spec.track, "ball_weights"),
                     (spec.track, "carrier_weights"),(spec.track,"identity_weights")):
        value = getattr(obj, key)
        if value and Path(value).is_absolute():continue
        managed = DATA_ROOT / "models" / Path(value).name if value else None
        if managed is not None and managed.is_file():
            setattr(obj,key,str(managed));continue
        bundled=REPO_ROOT / "data/models" / Path(value).name if value else None
        if bundled is not None and bundled.is_file():
            setattr(obj,key,str(bundled));continue
        if value and not Path(value).is_absolute() and (REPO_ROOT / value).exists():
            setattr(obj, key, str(REPO_ROOT / value))
        elif key=="identity_weights" and value and not Path(value).is_absolute():
            setattr(obj,key,str(REPO_ROOT/value))
    def progress(*args,**kwargs):
        message=" ".join(str(a) for a in args).strip()
        if "SAM" in message or "reacquisition" in message or "automatic formation:" in message or "player association" in message:
            _progress("tracking",message)
        elif "frames," in message or "detections:" in message or "decoded" in message:
            _progress("detection",message)
        elif "anchor:" in message or "paint calibration:" in message:
            _progress("calibration","Finding the field geometry")
        elif "camera motion:" in message:
            _progress("calibration", "Following camera movement across the clip")
        elif "field marks:" in message:
            _progress("calibration", "Rechecking field markings as the camera moves")
        elif "uniforms:" in message:
            _progress("roster", "Separating team uniforms")
        elif "jerseys:" in message:
            _progress("jerseys",message)
        elif "role check" in message:
            _progress("roster",message)
        elif "automatic pass:" in message:
            _progress("ball",message)
    res = rendermod.render(spec, root=RUNS, log=progress)
    before_preview = time.perf_counter()
    assets = {}
    problems = list(res.problems)
    if res.track is None and res.stages.get("film") == "image":
        assets["filmTracks"] = f"/video/clips/{name}/film-tracks"
    if res.track is not None and res.track.meta.get("registration", {}).get("trustworthy") is False:
        # Keep the failed stage timings, but never offer an asset that the
        # coordinate validation in the playback endpoint will reject.
        message = "Field calibration is unreliable. Review the original footage."
        return {"clip":name, "hasTrack":False, "analysisReady":False,
                "sourceUrl":f"/video/clips/{name}/source", "assets":{},
                "analysisBlockers":[message], "problems":[*problems, message],
                "stages":dict(res.stages), "stageSeconds":dict(res.timings),
                "seconds":round(res.seconds, 1)}
    if res.track is not None:
        assets["track"] = f"/video/clips/{name}/track"
        assets["tracking"] = f"/video/clips/{name}/tracking"
        assets["trackingCsv"] = f"/video/clips/{name}/tracking.csv"
        assets["trackingMetadata"] = f"/video/clips/{name}/tracking/metadata"
        assets["rawTrack"] = f"/video/clips/{name}/track/raw"
        for source, dest in (("sidebyside.mp4", "reconstruction.mp4"),
                             ("ball-preview.mp4", "ball-tracking.mp4")):
            path = RUNS / name / source
            if res.stages.get("render") == "on-demand":
                if source == "sidebyside.mp4" or res.track.meta.get("ball", {}).get("image_observations"):
                    assets["reconstruction" if dest == "reconstruction.mp4" else "ballPreview"] = (
                        f"/video/clips/{name}/{dest}")
                continue
            if path.exists() and (source != "ball-preview.mp4" or
                                  res.track.meta.get("ball", {}).get("image_observations")):
                if _browser_video(path, path.with_name(dest)):
                    assets["reconstruction" if dest == "reconstruction.mp4" else "ballPreview"] = (
                        f"/video/clips/{name}/{dest}")
                else:
                    problems.append("ffmpeg is unavailable; install it for browser-playable previews")
    before_review = time.perf_counter()
    readiness = _player_payload(name)[0] if res.track is not None and res.track.frames else {}
    timings = dict(getattr(res, "timings", {}))
    timings.update(preview=round(before_review-before_preview, 3),
                   review=round(time.perf_counter()-before_review, 3))
    return {"clip": name, "problems": problems, "sourceUrl": f"/video/clips/{name}/source",
            "analysisReady":readiness.get("analysisReady",False),
            "analysisMode":readiness.get("analysisMode"),
            "analysisBlockers":readiness.get("analysisBlockers",["no tracking frames"]),
            "trackingQuality":readiness.get("trackingQuality"),
            "stages": dict(res.stages), "seconds": round(res.seconds, 1), "stageSeconds": timings,
            "hasTrack": res.track is not None, "assets": assets,
            "teams": res.track.meta.get("teams") if res.track is not None else None,
            "ball": res.track.meta.get("ball") if res.track is not None else None}



def _browser_video(source: Path, dest: Path) -> bool:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return False
    subprocess.run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-threads", "2",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest)],
                   check=True, timeout=600, capture_output=True)
    return True


@router.get("/clips/{name}/track/raw", summary="Internal sparse tracker output for diagnostics")
def raw_track(name: str):
    _name(name)
    path = RUNS / name / "track.json"
    if not path.exists():
        raise HTTPException(404, f"no track for {name} — run it first, and if the "
                                 f"run refused, read its problems")
    return json.loads(path.read_text())


def _require_field_coordinates(raw, name):
    if raw.get("meta", {}).get("registration", {}).get("trustworthy") is False:
        raise HTTPException(422, {"analysisReady": False,
            "analysisBlockers": ["Field calibration is unreliable; yard-coordinate replay is unavailable."],
            "sourceUrl": f"/video/clips/{name}/source"})
    problems = _roster_problems(raw)
    if problems:
        raise HTTPException(409, {"analysisReady":False,"analysisBlockers":problems,
            "reanalyzeUrl":f"/video/clips/{name}/reanalyze"})


def _require_current_identities(raw, spec):
    if spec and spec.track.full_roster_frame is not None:
        identity = raw.get("meta",{}).get("identity",{})
        if (identity.get("anchorSourceFrame") != spec.track.full_roster_frame or
                identity.get("operatorAnchors",[]) != spec.track.identity_anchors):
            raise HTTPException(409,"identity configuration changed; rerun the clip before consuming its play")


@lru_cache(maxsize=64)
def _original_size(path, version):
    from gridiron_tracking.video import VideoSource
    with VideoSource(path) as video:
        return video.info.size


def _prepared(name):
    raw = raw_track(name)
    _require_field_coordinates(raw, name)
    _tracking()
    from gridiron_tracking.contract import PlayTrack
    from gridiron_tracking.video_play import prepared
    spec = _load_clip(name) if (SPEC_DIR / f"{name}.json").is_file() else None
    _require_current_identities(raw, spec)
    # Older uploads contain pixel observations but predate the image size
    # field. Read only the header of the matching local recording once.
    clip = raw.get("meta", {}).get("clip") or {}
    if spec and not clip.get("image_size") and raw["meta"].get("identity", {}).get("sourceBoxes"):
        source = _source_path(spec)
        try:
            clip["image_size"] = _original_size(str(source), source.stat().st_mtime_ns)
        except (OSError, RuntimeError, ValueError):
            pass
    try:
        return prepared(PlayTrack.from_json(raw), spec.bdb if spec else {}, spec.reviewed_pass if spec else {})
    except (ValueError, KeyError) as e:
        raise HTTPException(422,str(e)) from e


def _source_mapping(out,name):
    clip=out.meta.get("clip",{});fps=out.meta.get("fps_in")
    if not name or not fps:return None
    if not (SPEC_DIR/f"{name}.json").is_file():return None
    spec=_load_clip(name)
    if not _source_path(spec).is_file():return None
    source = _source_path(spec)
    # For a clip opening in motion the automatic tracker uses the first source
    # frame as time zero. Keep the video linked without creating a snap event.
    origin = clip.get("snap_source_frame")
    offset = 0.0 if origin is None else (origin-spec.start)/fps
    return {"url":f"/video/clips/{name}/source-preview.mp4","snapSeconds":offset,
            "startSeconds": spec.start / fps,
            "videoId": source.stem if source.parent.resolve() == UPLOADS.resolve() else ""}


def _appearance(doc, out, name):
    # Use only a registered local clip. Never read a path embedded in a tracking export.
    if not name or not (SPEC_DIR / f"{name}.json").is_file():
        return
    try:
        from gridiron_tracking.uniforms import estimate, pad_scales
        kits = estimate(out, _source_path(_load_clip(name)))
        if kits:
            doc["filmKits"] = kits
        widths = pad_scales(out)
        for player in doc.get("players", []):
            key = player.get("trackId")
            if key in widths:
                player["padScale"] = widths[key]
    except Exception:
        # A codec or optional colour estimate must never make an existing replay unavailable.
        import logging
        logging.getLogger(__name__).debug("Uniform sampling unavailable", exc_info=True)


def _public_play(name, example=False, *, summary=None):
    if example:
        raw = _example_track(name)
        from gridiron_tracking.video_play import prepared
        out, report = prepared(raw)
    else:
        out, report = _prepared(name)
    from gridiron_tracking.video_play import document
    doc = document(out,report)
    # Reuse the very same prepared coordinates that produced the document.
    # Reading and smoothing the track again here can also race a new edit.
    readiness = _summary_for_play(out, report)
    if summary is not None:
        summary.update(readiness)
    doc["analysisReady"] = readiness.get("analysisReady",False)
    doc["analysisBlockers"] = readiness.get("analysisBlockers",[])
    doc["analysisMode"] = readiness.get("analysisMode")
    doc["analysisNote"] = readiness.get("analysisNote")
    mapping = None if example else _source_mapping(out, name)
    if mapping:
        doc["sourceVideo"]=mapping
        _appearance(doc, out, name)
    return doc


def _player_payload(name):
    """Hand off one finished, immutable replay from the upload job to Unity.

    Never cache inference inputs. Version the response by every editable
    artifact, including replacement of a same-size file by atomic rename.
    Long tracks and older clips without a source take the uncached path.
    """
    _name(name)
    path = RUNS / name / "track.json"
    spec = SPEC_DIR / f"{name}.json"
    model = REPO_ROOT / "packages/counterfactual/models/short_motion.joblib"

    try:
        track_key = _file_version(path)
        spec_key = _file_version(spec)
        source = _source_path(_load_clip(name))
        key = (track_key, spec_key, _file_version(model) if model.is_file() else None,
               _file_version(source))
    except OSError:
        return _encode_play(name)
    if track_key[2] > 2_000_000:
        return _encode_play(name)
    return _latest_payload(name, key)


@lru_cache(maxsize=1)
def _latest_payload(name, version):
    global _recent_summary
    summary = {}
    payload = _encode_play(name, summary)
    _recent_summary = (name,version[:3],summary)
    return payload


def _encode_play(name, summary=None):
    doc = _public_play(name,summary=summary)
    readiness = {k: doc.get(k) for k in
                 ("analysisReady", "analysisMode", "analysisBlockers", "trackingQuality")}
    return readiness, JSONResponse(doc).body


@router.get("/clips/{name}/track", response_model=PlayDetail, summary="Hindsight play JSON, same contract as /plays/{id}")
@router.get("/clips/{name}/tracking", response_model=PlayDetail, summary="Hindsight play JSON, produced by to_play_json")
def track(name: str):
    return Response(_player_payload(name)[1], media_type="application/json")


@router.post("/clips/{name}/pass-review", summary="Supply a film-reviewed completed pass and its carriers")
def pass_review(name: str, req: PassReviewRequest):
    spec = _load_clip(name)
    _tracking()
    from gridiron_tracking.contract import PlayTrack
    from gridiron_tracking.video_play import play_json
    raw = raw_track(name)
    _require_field_coordinates(raw, name)
    _require_current_identities(raw, spec)
    try:
        play_json(PlayTrack.from_json(raw),spec.bdb,req.model_dump(exclude_none=True))
    except (ValueError,KeyError) as e:
        raise HTTPException(422,str(e)) from e
    spec.reviewed_pass = req.model_dump(exclude_none=True)
    spec.save(SPEC_DIR)
    return JSONResponse(_public_play(name))


@router.post("/clips/{name}/identities", summary="Anchor a checked full formation and optional identity corrections")
def identity_review(name: str, req: IdentityReviewRequest):
    spec = _load_clip(name)
    for frame in [req.fullRosterFrame]+[a.frame for a in req.anchors]:
        if frame < spec.start or (spec.stop is not None and frame >= spec.stop):
            raise HTTPException(422,"identity frames must be inside the clip window")
    for a in req.anchors:
        if not re.fullmatch(r"p\d{2}",a.playerId) or int(a.playerId[1:]) >= 2*spec.track.max_team_players:
            raise HTTPException(422,"anchors must name formation IDs p00..p21")
        if not all(math.isfinite(v) for v in a.field):
            raise HTTPException(422,"identity field points must be finite")
    if len({(a.frame,a.playerId) for a in req.anchors}) != len(req.anchors):
        raise HTTPException(422,"duplicate frame/player identity anchors")
    spec.track.full_roster_frame = req.fullRosterFrame
    spec.track.identity_anchors = [a.model_dump() for a in req.anchors]
    spec.save(SPEC_DIR)
    return {"clip":name,"rerunRequired":True,"next":f"POST /video/clips/{name}/run"}


@router.post("/clips/{name}/review", summary="Run the play model on validated video tracking")
def review(name: str):
    out, report = _prepared(name)
    return _review_play(out, report)


@router.post("/examples/{name}/review", summary="Run the play model on a checked video example")
def review_example(name: str):
    _tracking()
    from gridiron_tracking.video_play import prepared
    out, report = prepared(_example_track(name))
    return _review_play(out, report)


class WhatIfRequest(BaseModel):
    kind: Literal["pass", "run"]
    playerNflId: int = Field(default=0, ge=0)
    direction: Literal["left", "middle", "right"] = "middle"


def _scenario_document(name, example):
    return _public_play(name, example=example)


@router.get("/clips/{name}/what-if/options")
def clip_what_if_options(name: str):
    from .scenarios import options
    return options(_scenario_document(name, False))


@router.get("/examples/{name}/what-if/options")
def example_what_if_options(name: str):
    from .scenarios import options
    return options(_scenario_document(name, True))


def _what_if(name, req, example):
    from .scenarios import create
    try:
        return create(_scenario_document(name, example), req.kind, req.playerNflId, req.direction)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


@router.post("/clips/{name}/what-if")
def clip_what_if(name: str, req: WhatIfRequest):
    return _what_if(name, req, False)


@router.post("/examples/{name}/what-if")
def example_what_if(name: str, req: WhatIfRequest):
    return _what_if(name, req, True)


def _review_play(out, report):
    import sys
    path = str(REPO_ROOT / "packages" / "counterfactual")
    if path not in sys.path:
        sys.path.insert(0,path)
    mode, reason = _review_mode(out, report)
    if mode is None:
        raise HTTPException(422,{"analysisReady":False,
            "analysisBlockers":[*report.blockers,*([reason] if reason else [])]})
    if mode == "spatial":
        from gridiron_counterfactual.spatial_review import video_review
        try:
            forecast, recommendation = video_review(out, report)
        except (ValueError, FileNotFoundError, OSError) as error:
            raise HTTPException(422,{"analysisReady":False,"analysisBlockers":[str(error)]}) from error
        flat = forecast.get("recommendation") or {}
        recommendation = {**recommendation, **flat}
        mapping = _source_mapping(out, out.meta.get("clip",{}).get("name"))
        if mapping: forecast["sourceVideo"] = mapping
        if mapping: _appearance(forecast, out, out.meta["clip"]["name"])
        return {"analysisMode":mode, "recommendation":recommendation,"trackingQuality":out.meta.get("tracking_quality",{}),
                "notes":forecast.get("dataNotes",[]),"reviewOnly":bool(forecast.get("reviewOnly")),
                "forecast":forecast}

    from gridiron_counterfactual.review import review_play
    from gridiron_counterfactual.forecast import with_alternative_ball, ILLUSTRATIVE_BALL_NOTE
    from gridiron_tracking.hindsight import to_play_json
    try:
        result = review_play(out)
    except FileNotFoundError as e:
        raise HTTPException(503,str(e)) from e
    except ValueError as e:
        raise HTTPException(422,str(e)) from e
    if result.recommendation is None:
        raise HTTPException(422,"The model could not identify a supported receiver decision for this clip.")
    # A run verdict must not be displayed as a different pass target.
    call = result.recommendation.call.type if result.recommendation else None
    if call == "punt":
        raise HTTPException(422,"The model suggests considering a punt; punt replays are not supported.")
    if call == "run":
        from .scenarios import create
        from gridiron_tracking.video_play import document
        combined = create(document(out, report), "run")
        combined["scenario"]["author"] = "model"
        combined["scenario"]["assumptions"][0] = "The model suggests considering a run; this path is an unscored illustration."
        from .play_review import flat_recommendation
        combined.update(suggested=True, recommendation=flat_recommendation(result.recommendation))
        mapping = _source_mapping(out, out.meta.get('clip',{}).get('name'))
        if mapping: combined['sourceVideo'] = mapping
        if mapping: _appearance(combined, out, out.meta["clip"]["name"])
        return {**result.to_json(), "analysisMode":mode, "trackingQuality":out.meta["tracking_quality"], "forecast":combined}
    scenario=with_alternative_ball(out,result.forecast,result.recommendation)
    combined = to_play_json(scenario)
    from .play_review import flat_recommendation
    combined["recommendation"] = flat_recommendation(result.recommendation)
    if scenario.meta.get("alternative_ball"):
        combined.setdefault("provenance",{})["alternativeBall"]=scenario.meta["alternative_ball"]
        result.notes.append(ILLUSTRATIVE_BALL_NOTE)
    start = result.forecast.frames[0].t
    combined["simulationStartFrameId"] = min(i+1 for i,f in enumerate(out.frames) if f.t >= start)
    from gridiron_tracking.replay_stability import stabilize_document
    combined=stabilize_document(combined)
    mapping=_source_mapping(out,out.meta.get('clip',{}).get('name'))
    if mapping:combined['sourceVideo']=mapping
    if mapping: _appearance(combined, out, out.meta["clip"]["name"])
    return {**result.to_json(), "analysisMode":mode, "trackingQuality":{**out.meta["tracking_quality"],
            "notes":[*out.meta["tracking_quality"].get("notes",[]),*([ILLUSTRATIVE_BALL_NOTE] if scenario.meta.get("alternative_ball") else [])]},
            "forecast":combined}


def _review_mode(out, report):
    """Prefer the pass-flight review, then fall back to the gated space review."""
    if out.meta.get("tracking_quality", {}).get("cameraWarnings"):
        return None, None  # The preparation report already carries the field blocker.
    import sys
    counterfactual_path=str(REPO_ROOT/"packages"/"counterfactual")
    if counterfactual_path not in sys.path:
        sys.path.insert(0,counterfactual_path)
    if report.reviewable:
        try:
            from gridiron_counterfactual.review import review_play
            result = review_play(out)
            if result.recommendation and result.recommendation.call.type != "punt":
                return "pass", None
        except (ValueError, FileNotFoundError, OSError) as error:
            pass_reason = str(error)
        else:
            pass_reason = "The pass model did not return a supported recommendation."
    else:
        pass_reason = None
    try:
        from gridiron_counterfactual.spatial_review import video_review
        video_review(out, report)
        return "spatial", None
    except (ValueError, FileNotFoundError, OSError, KeyError, TypeError) as error:
        return None, str(error) if pass_reason is None else f"{pass_reason} {error}"


def _tracking_rows(name):
    raw = raw_track(name)
    _require_field_coordinates(raw, name)
    _tracking()
    from gridiron_tracking import bdb
    from gridiron_tracking.contract import PlayTrack
    from gridiron_tracking.ball import revise_play
    options = _load_clip(name).bdb if (SPEC_DIR / f"{name}.json").is_file() else {}
    track = PlayTrack.from_json(raw)
    revise_play(track)
    return bdb.convert(track, options)


@router.get("/clips/{name}/tracking/rows", response_model=list[BDBTrackingRow],
            summary="Big Data Bowl 2025 tracking JSON rows")
def tracking_rows(name: str):
    return _tracking_rows(name)[0]


@router.get("/clips/{name}/tracking.csv", summary="Big Data Bowl 2025 tracking CSV, exact 18-column header")
def tracking_csv(name: str):
    _tracking()
    from gridiron_tracking import bdb
    rows, _ = _tracking_rows(name)
    return Response(bdb.to_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}.tracking.csv"'})


@router.get("/clips/{name}/tracking/metadata", summary="Tracking field provenance and synthetic identifier map")
def tracking_metadata(name: str):
    return _tracking_rows(name)[1]


@router.get("/clips/{name}/report", summary="How much of the clip to believe")
def report(name: str):
    _name(name)
    path = RUNS / name / "report.txt"
    if not path.exists():
        raise HTTPException(404, f"no report for {name}")
    return Response(content=path.read_text(), media_type="text/plain")


@router.get("/clips/{name}/sidebyside.mp4", summary="The clip beside the reconstruction")
def sidebyside(name: str):
    return _preview(name, "sidebyside.mp4")


@router.get("/clips/{name}/reconstruction.mp4", summary="Browser-playable tracking replay")
def reconstruction(name: str):
    return _preview(name, "reconstruction.mp4")


@router.get("/clips/{name}/ball-tracking.mp4", summary="Browser-playable slow-motion ball preview")
def ball_preview(name: str):
    return _preview(name, "ball-tracking.mp4")


def _movie_path(name: str, filename: str) -> Path:
    directory = RUNS / name
    manifest = directory / "preview-plan.json"
    if not manifest.is_file():
        return directory / filename
    from gridiron_tracking import preview
    with _preview_guard:
        lock = _preview_locks.setdefault("movie:" + name, threading.Lock())
    with lock:
        plan = json.loads(manifest.read_text())
        if preview.revision(directory) != plan["revision"]:
            raise HTTPException(409, "Tracking changed during export. Retry when ready.")
        # Never serve an old eager movie after rebuilding a clip. Keep only
        # one cached revision per format and publish it by atomic rename.
        target = directory / ("export-" + filename)
        stamp = target.with_suffix(".sha256")
        if target.is_file() and stamp.is_file() and stamp.read_text() == plan["revision"]:
            return target
        spec = _load_clip(name)
        source = _source_path(spec)
        ball = filename == "ball-tracking.mp4"
        if ball and not raw_track(name)["meta"].get("ball", {}).get("image_observations"):
            raise HTTPException(404, "This play has no observed flight")
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            draft = Path(tmp) / "raw.mp4"
            try:
                preview.make(directory, source, draft, plan, ball_only=ball)
                if filename != "sidebyside.mp4":
                    encoded = Path(tmp) / filename
                    if not _browser_video(draft, encoded):
                        raise HTTPException(503, "A video encoder is required to export this preview")
                    draft = encoded
                if preview.revision(directory) != plan["revision"]:
                    raise HTTPException(409, "Tracking changed during export. Retry when ready.")
                stamp.unlink(missing_ok=True)
                draft.replace(target)
                stamp.write_text(plan["revision"])
            except (ValueError, OSError, subprocess.SubprocessError) as error:
                raise HTTPException(503, "Unable to export video preview") from error
        return target


def _preview(name: str, filename: str):
    _name(name)
    path = _movie_path(name, filename)
    if not path.is_file():
        raise HTTPException(404, f"no {filename} for {name}")
    return FileResponse(path, media_type="video/mp4")
