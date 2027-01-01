"""Offline, single-shot football analysis. Files live only for the request."""

import math
import os
import shutil
import sys
import tempfile
import threading
from itertools import combinations
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .store import REPO_ROOT
from .movement import project_end, summarize_movement

router = APIRouter()
MAX_BYTES = 50 * 1024**2
MAX_FRAMES = 150
MAX_PIXELS = 140_000_000  # BGR frames remain in memory through tracking.
_worker = threading.BoundedSemaphore(1)
_install = "Install apps/api/requirements-video.txt in the API environment and restart the server."
_model = "Set HINDSIGHT_YOLOX_MODEL to the local OpenCV Zoo YOLOX-S ONNX file on the server."
_geometry = "Use distinct, matching landmarks spread across both axes of the first frame and field."
_no_tracks = "No stable player tracks. Check the landmarks and use a clear shot with larger players."


class Landmark(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    u: float = Field(ge=0, le=1)
    v: float = Field(ge=0, le=1)
    x: float = Field(ge=0, le=120)
    y: float = Field(ge=0, le=160 / 3)


class Calibration(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    points: list[Landmark] | None = Field(default=None, min_length=4, max_length=12)
    level: Literal["nfl", "college", "high_school"] | None = None
    wide: bool | None = None
    propagate: bool = True
    snap_frame: int = Field(default=0, ge=0, lt=1800)  # 15 s at the maximum 120 fps.


def _fit(calibration: Calibration, width: int, height: int):
    import numpy as np
    from gridiron_tracking.registration.homography import Homography, dlt_homography

    field = np.array([(p.x, p.y) for p in calibration.points])
    image = np.array([(p.u * width, p.v * height) for p in calibration.points])
    # A homography needs four correspondences with no three collinear. Extra
    # points along yard lines are fine as long as one such quartet exists.
    quartets = list(combinations(range(len(field)), 4))
    for pts, minimum in ((field, .25), (image, min(width, height) * .01)):
        if (len(np.unique(pts, axis=0)) != len(pts)
                or np.linalg.svd(pts - pts.mean(axis=0), compute_uv=False)[-1] < minimum):
            raise HTTPException(422, _geometry)
        triangles = list(combinations(range(len(pts)), 3))
        area = np.abs(np.linalg.det(np.column_stack((pts, np.ones(len(pts))))[triangles]))
        valid = {t for t, a in zip(triangles, area) if a > .001 * np.ptp(pts, axis=0).prod()}
        quartets = [q for q in quartets if all(t in valid for t in combinations(q, 3))]
        if not quartets:
            raise HTTPException(422, _geometry)
    # Even a zero-residual fit may fold the field. The projective denominator
    # must retain one sign throughout the convex hull of the clicked region.
    h = Homography(dlt_homography(field, image))
    depth = field @ h.H[2, :2] + h.H[2, 2]
    if np.linalg.cond(h.H) > 1e10 or depth.min() <= 0 <= depth.max():
        raise HTTPException(422, _geometry)
    errors = h.reprojection_error_yards(field, image)
    if not np.isfinite(errors).all() or errors.max() > 1.5:
        raise HTTPException(422, _geometry)
    return h.H.tolist(), round(float(np.sqrt(np.mean(errors**2))), 3)


def _movement(result, frames, fps, fit_error, warnings):
    # A 10 Hz output can contain repeated source frames at lower input rates.
    # A large reprojection residual also undermines comparisons over a half
    # second even when registration was good enough to show the whole play.
    if fps < 10 or fit_error > .75 or result.agreement < .6:
        warnings.append("Movement estimates withheld. Use at least 10 fps, clear players and closer field alignment.")
        return {pid: {**record, "projection": None}
                for pid, record in summarize_movement(frames, set(), {}).items()}
    reliable = {pid for pid, check in result.report.players.items() if check.agreement >= .7}
    matched = {f.frame_index: set(f.matched_ids) for f in result.report.frames}
    noise = math.hypot(result.spec.track.measurement_noise, fit_error)
    movement = summarize_movement(frames, reliable, matched, noise)
    if not any(record["observed_seconds"] for record in movement.values()):
        warnings.append("No reliable half-second of continuous movement. Use a closer, longer shot.")
    try:
        project_end(frames, movement, matched, reliable, result.n_frames - 1, fps, noise)
    except (ImportError, FileNotFoundError):
        # An installation without the motion model can still measure film.
        for record in movement.values():
            record["projection"] = None
        warnings.append("Motion model unavailable. Showing tracked positions without projections.")
    return movement


def _summarize(result, fps, fit_error, truncated, estimate=None):
    from gridiron_tracking.contract import RATE
    from gridiron_tracking.interactions import engagements
    from .coverage import summarize_coverage

    track = result.track
    if not track or not track.frames or not track.roster:
        if any("camera motion" in problem for problem in result.problems):
            raise HTTPException(422, "Camera motion was unclear. Use one continuous shot. "
                                "For a stationary camera, set propagate to false.")
        raise HTTPException(422, _no_tracks)
    if not track.meta.get("registration", {}).get("trustworthy"):
        raise HTTPException(422, _geometry)
    warnings = list(result.problems)
    if estimate is not None:
        warnings.extend(estimate.warnings)
        if estimate.relative:
            warnings.append("Set landmarks manually to establish the downfield origin.")
    if truncated:
        warnings.append(f"Only the first {result.n_frames} video frames were analyzed. "
                        "Trim or downscale the clip for a longer analysis window.")
    if not math.isfinite(result.agreement) or not math.isfinite(result.team_separation):
        raise HTTPException(422, "Cannot verify player positions. Try a clearer, continuous shot.")
    if result.agreement < .6:
        warnings.append("Many positions miss the detected people. Check calibration and camera motion.")
    teams = result.team_separation >= 20  # Minimum reliable Lab separation in detect.color.
    if not teams:
        warnings.append("Jersey colors could not reliably separate the two teams.")
    frames = []
    ids = set()
    width, height = result.registration.image_size
    for f in track.frames:
        players = []
        for pid, p in f.players.items():
            if (pid not in track.roster or not 0 <= p.x <= 120 or not 0 <= p.y <= 160 / 3
                    or not math.isfinite(p.s)):
                continue
            ids.add(pid)
            team = track.roster[pid].team
            players.append(dict(id=pid, team=team if teams and team in ("teamA", "teamB") else "unknown",
                                x=round(p.x, 3), y=round(p.y, 3), speed=round(p.s, 3)))
        if players:
            index = round(f.t * fps) + result.spec.snap_frame
            # Use the source camera at the sample's actual time. Do not fill
            # through missing camera poses or clamp offscreen players to a border.
            pose = result.registration.at(index) if 0 <= index < result.n_frames else None
            if pose is not None:
                image = pose.to_image([(p["x"], p["y"]) for p in players])
                for p, (u, v) in zip(players, image):
                    if 0 <= u < width and 0 <= v < height:
                        p.update(u=round(float(u / width), 6), v=round(float(v / height), 6))
            frames.append(dict(t=f.t, source_frame=index, players=players))
    if len(frames) < 2:
        raise HTTPException(422, _no_tracks)

    # Do not let a guessed ball carrier turn proximity into a tackle.
    contacts = []
    if teams and result.agreement >= .6:
        for event in engagements(track, poss=[]):
            if (event.a in ids and event.b in ids
                    and {track.roster[event.a].team, track.roster[event.b].team} == {"teamA", "teamB"}):
                contacts.append(event.to_json())
    return {
        "mode": "field",
        "frames": frames,
        "coverage": summarize_coverage(result, frames),
        "movement": _movement(result, frames, fps, fit_error, warnings),
        "quality": dict(agreement=round(result.agreement, 4), tracks=len(ids), frames=len(frames),
                        boxes=result.n_boxes, decoded_frames=result.n_frames,
                        camera_coverage=track.meta["registration"].get("coverage"),
                        team_separation=round(result.team_separation, 2), landmark_rms_yards=round(fit_error, 3)),
        "provenance": dict(detector="OpenCV YOLOX-S", registration=result.stages["register"],
                           calibration="auto" if estimate is not None else "manual",
                           relative=bool(estimate and estimate.relative), wide=result.spec.detect.tiles > 1,
                           method=estimate.method if estimate else "manual landmarks",
                           line_count=estimate.line_count if estimate else None,
                           level=result.spec.register.level, fps=fps, output_fps=RATE,
                           units="yards", speed_units="yards/second", time_origin="snap_frame",
                           snap_frame=result.spec.snap_frame, anchor_frame=result.spec.register.frame, ball_tracked=False,
                           positions="Projected, smoothed person tracks. IDs are local to this clip.",
                           projection=("Estimated position 0.5 seconds after the final tracked sample, from "
                                       "nine smoothed positions. t and source_frame identify the origin. "
                                       "radius_yards is the 80th percentile error on held-out plays with "
                                       "added noise from one game. Actual video errors can be larger."),
                           movement=("Estimates over continuous visible segments of at least 0.5 s. "
                                     "Peak speed uses 0.5 s displacement ending at peak_speed_t. "
                                     "Turns require at least 45 degrees with 1.75 yards in both half-seconds. "
                                     "Closest is the minimum three-sample median gap to a detected opposing jersey. "
                                     "Null means insufficient evidence or movement below the noise threshold."),
                           agreement="Fraction of tracks projecting onto distinct detector boxes.",
                           teams="jersey color clusters" if teams else "unknown"),
        "interactions": dict(engagements=contacts, inferred=True,
                             basis="Opposing jersey colors and proximity over time. No ball or possession tracking."),
        "warnings": warnings,
    }


def _process(spec, root, width, height, count, calibration):
    import cv2
    import numpy as np
    from gridiron_tracking.render import render
    from .auto_video import image_analysis, prepare_auto
    from .coverage import configure_full_field

    def fallback(reason):
        return image_analysis(spec, root, width, height, count, MAX_PIXELS, reason=reason)

    estimate = None
    if calibration.points is None:
        estimate = prepare_auto(spec, width, height, calibration)
        if estimate is None:
            return fallback("There were not enough reliable field markings to establish yard distances.")
        fit_error = float(estimate.rms_yards)
    else:
        spec.register.level = calibration.level or "nfl"
        spec.register.homography, fit_error = _fit(calibration, width, height)
        if calibration.wide:
            configure_full_field(spec, tiled=True)

    # A registration is always pinned locally. Never dispatch to the pipeline's
    # optional online vision provider, including after an unsuccessful fit.
    try:
        result = render(spec, root=root, emit_video=False, max_decoded_pixels=MAX_PIXELS, log=lambda _: None)
    except (ValueError, cv2.error, np.linalg.LinAlgError):
        # Only recover when local detection already succeeded. Decode and
        # model errors must retain their own status codes and explanations.
        if estimate is None or not (spec.run_dir(root) / f"boxes-{spec.key('detect')}.json").exists():
            raise
        return fallback("Automatic field alignment failed during tracking.")
    if spec.snap_frame >= result.n_frames:
        raise HTTPException(422, "The clip ended before the selected snap. Check the file and snap_frame.")
    if estimate is not None:
        coverage = result.track.meta["registration"].get("coverage", 1) if result.track else 0
        if coverage < .75 or not math.isfinite(result.agreement) or result.agreement < .6:
            return fallback("The field alignment did not stay reliable throughout the shot.")
    try:
        return _summarize(result, spec.fps, fit_error, result.n_frames < count, estimate)
    except HTTPException as exc:
        if estimate is None or exc.status_code != 422:
            raise
        return fallback("The automatic field fit could not support reliable yard measurements.")


def _analyze(upload, calibration, weights):
    # Keep the base API usable when the optional tracking stack is absent.
    checkout = str(REPO_ROOT / "packages" / "tracking")
    if checkout not in sys.path:
        sys.path.append(checkout)
    import cv2
    from gridiron_tracking.clips import ClipSpec, DetectSpec, RegisterSpec, TrackSpec
    from gridiron_tracking.contract import RATE
    from .auto_video import restore_timeline, sample_long_clip

    with tempfile.TemporaryDirectory(prefix="hindsight-video-") as folder:
        root = Path(folder)
        path = root / "clip.mp4"
        # Never hand a user-supplied path, URL or text playlist to the decoder.
        header = upload.file.read(12)
        if header[4:8] != b"ftyp" or not 16 <= int.from_bytes(header[:4], "big") <= upload.size:
            raise HTTPException(415, "Upload an MP4 or MOV video file.")
        upload.file.seek(0)
        with path.open("wb") as out:
            shutil.copyfileobj(upload.file, out)
        cap = cv2.VideoCapture(str(path))
        try:
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        finally:
            cap.release()
        if width <= 0 or height <= 0 or count < 3 or not 1 < fps <= 120:
            raise HTTPException(422, "Cannot read this clip. Export a longer, constant frame rate MP4 (up to 120 fps).")
        if max(width, height) > 1920 or min(width, height) > 1080:
            raise HTTPException(413, "Downscale the video to 1920×1080 or smaller.")
        stop = min(count, MAX_FRAMES, MAX_PIXELS // (width * height))
        sample = (calibration.points is None and stop < count and fps >= RATE and
                  (fps > RATE or stop < MAX_FRAMES))
        if not sample and calibration.snap_frame >= stop:
            raise HTTPException(422, f"Choose a snap_frame between 0 and {stop - 1} or trim the clip.")
        spec = ClipSpec(
            name="analysis", video=str(path), start=0, stop=stop, snap_frame=calibration.snap_frame, fps=fps,
            detect=DetectSpec(backend="yolox", weights=str(weights), tiles=1, max_players=44, field_margin=0),
            register=RegisterSpec(mode="pinned", level=calibration.level, frame=0,
                                  propagate=calibration.propagate, resnap=False),
            track=TrackSpec(ball=False, pre_teams=True, team_cost=2.0),
        )
        try:
            if sample:
                (width, height), indices, read = sample_long_clip(spec, width, height, count, MAX_FRAMES, MAX_PIXELS)
                data = _process(spec, root, width, height, len(indices), calibration)
                restore_timeline(data, indices, read, fps, calibration.snap_frame)
                data["warnings"].append(f"Sampled {len(indices)} frames at {spec.fps:g} fps and "
                                        f"{width}×{height}. Times refer to the original video.")
                if read < count:
                    data["warnings"].insert(0, f"Only the first {read / fps:.2f} seconds were read. "
                                            "Trim to a single play to analyze a later section.")
            else:
                data = _process(spec, root, width, height, count, calibration)
            quality = data["quality"]
            quality.update(analysis_frames=spec.stop if sample else quality["decoded_frames"],
                           truncated=quality["decoded_frames"] < count)
            data["provenance"].update(resampled=sample, analysis_fps=spec.fps,
                                      analysis_width=width, analysis_height=height)
            return data
        except cv2.error as exc:
            if "dnn" in str(exc.file).lower():
                raise HTTPException(503, _model) from None
            raise HTTPException(422, "OpenCV could not process this clip. Re-export as a constant frame rate MP4.") from None
        except ValueError as exc:
            if "YOLOX" in str(exc):
                raise HTTPException(503, _model) from None
            raise


async def _limited(request):
    # Apply the limit during parsing too, including chunked requests without Content-Length.
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BYTES + 32 * 1024:
            raise HTTPException(413, "Trim the video to 50 MiB or smaller.")
        yield chunk


@router.post("/analysis/video", openapi_extra={"requestBody": {"required": True, "content": {
    "multipart/form-data": {"schema": {"type": "object", "required": ["video"],
        "properties": {"video": {"type": "string", "format": "binary"},
                       "calibration": {"type": "string", "description": "Optional JSON settings or first-frame landmarks"}}}}
}}})
async def analyze_video(request: Request):
    """Upload a single-shot MP4/MOV for automatic analysis.

    The optional calibration JSON can supply 4–12 first-frame points mapping
    u,v (0–1 from top left) to x,y (yards downfield and across). Without points,
    field markings establish scale when possible. Otherwise only image positions
    are returned. Level can be nfl, college or high_school. Set propagate=false
    for a fixed camera, wide=true for overlapping crops or wide=false for speed.
    Times are seconds relative to snap_frame, defaulting to the first frame.
    Long automatic clips are sampled locally at up to 10 Hz and 720p for
    up to 15 seconds. Frame numbers and fps always refer to the upload.
    """
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Submit a video file as multipart form data.")
    try:
        from python_multipart.exceptions import MultipartParseError
    except ImportError:
        raise HTTPException(503, _install) from None
    try:
        form = await MultiPartParser(request.headers, _limited(request), max_files=1,
                                     max_fields=1, max_part_size=16 * 1024).parse()
    except (MultiPartException, MultipartParseError):
        raise HTTPException(422, "Supply one video file and at most one calibration JSON field.") from None
    try:
        video, raw = form.get("video"), form.get("calibration", "{}")
        if not isinstance(video, UploadFile) or not isinstance(raw, str) or set(form) - {"video", "calibration"}:
            raise HTTPException(422, "Supply a video file and optional calibration JSON.")
        if not video.size:
            raise HTTPException(422, "The video is empty.")
        if video.size > MAX_BYTES:
            raise HTTPException(413, "Trim the video to 50 MiB or smaller.")
        try:
            calibration = Calibration.model_validate_json(raw)
        except ValidationError as exc:
            error = exc.errors(include_input=False)[0]
            field = ".".join(map(str, error["loc"]))
            raise HTTPException(422, f"Invalid calibration {field}. {error['msg']}") from None
        weights = Path(os.getenv("HINDSIGHT_YOLOX_MODEL", ""))
        if weights.suffix.lower() != ".onnx" or not weights.is_file():
            raise HTTPException(503, _model)
        if not _worker.acquire(blocking=False):
            raise HTTPException(429, "A clip is already running. Retry after it finishes.")
        try:
            return await run_in_threadpool(_analyze, video, calibration, weights)
        except ImportError:
            raise HTTPException(503, _install) from None
        except (ValueError, RuntimeError, ArithmeticError):
            raise HTTPException(422, "Tracking failed. Check the video, frame rate and field landmarks.") from None
        finally:
            _worker.release()
    finally:
        await form.close()
