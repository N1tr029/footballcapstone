"""One video in, one side-by-side out. The same command for every clip.

This is the loop the whole stream is tuned in. Point it at a clip spec and it decodes,
detects, registers, tracks, assigns teams, finds the ball, scores the result against
the clip's own pixels, and writes the two-panel video — the footage with every recovered
position drawn back onto it, above the top-down recreation of the same instant.

Three properties matter more than what it does.

**It separates playback and movie export.** Desktop review uses the original
film and synchronized tracking. The optional movie uses a saved camera solve.
A missing registration is reported and blocks the reconstruction.

**It caches by stage, not by run.** Each stage's key covers exactly its own inputs, so
re-tracking after a tuning change is seconds and re-detecting is minutes, and the two do
not get confused. Detection on a 150-frame window with a tiled 'x' model is the expensive
step by an order of magnitude; nothing should re-run it because a colour changed.

**Every clip gets the same treatment.** The spec holds what differs between videos; the
code holds what does not. A change that helps Northwestern-Michigan and quietly breaks
the high-school clip shows up the moment ``--all`` is run, which is the only way a
pipeline that is meant to work on any upload ever gets there.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any

import numpy as np

from . import ball as ballmod
from . import carrier as carriermod
from . import field as fieldmod
from . import verify as verifymod
from .detection_stream import DetectionStream
from .clips import RUN_DIR, ClipSpec
from .contract import Ball, PlayTrack
from .detect import Detection
from .pipeline import PipelineConfig, PipelineResult, run as run_pipeline
from .video import VideoSource, VideoFrames, scanned_pixels, ScanPixels
from .storage import atomic_json

TEAM_COLORS = {"teamA": (242, 169, 59), "teamB": (79, 208, 242), "other": (150, 150, 150)}


@dataclass
class RenderResult:
    spec: ClipSpec
    out_dir: Path
    video: Path | None = None
    track: PlayTrack | None = None
    report: verifymod.VerifyReport | None = None
    registration: Any = None
    n_frames: int = 0
    n_boxes: int = 0
    n_detected: int = 0
    team_separation: float = 0.0
    ball: Any = None
    markers: Any = None
    stages: dict[str, str] = dc_field(default_factory=dict)
    timings: dict[str, float] = dc_field(default_factory=dict)
    problems: list[str] = dc_field(default_factory=list)
    seconds: float = 0.0

    @property
    def agreement(self) -> float:
        return self.report.agreement if self.report else float("nan")

    def summary(self) -> str:
        s = self.spec
        head = f"{s.name}  ({s.title or Path(s.video).name})"
        lines = [head, "-" * len(head)]
        if not self.n_frames:
            lines.append("  frames  none")
        else:
            # Two numbers when they differ: what the detector found, and what survived
            # being projected onto the field. The gap is the sideline and the crowd.
            box = f"{self.n_detected} boxes ({self.n_detected / self.n_frames:.1f} per frame)"
            if self.n_boxes != self.n_detected:
                box += f", {self.n_boxes} on the field"
            lines.append(f"  frames            {self.n_frames} decoded, {box}")
        if self.track is not None:
            ppf = np.median([len(f.players) for f in self.track.frames]) if self.track.frames else 0
            churn = len(self.track.roster) / ppf if ppf else float("nan")
            lines.append(f"  tracks            {len(self.track.roster)} for "
                         f"{len(self.track.frames)} output frames")
            # The number that says how badly identity is being lost. One man should leave
            # one track; anything above about 1.2 means the tracker is dropping people and
            # starting them again under a new name, which no amount of per-frame accuracy
            # fixes and which the agreement figure cannot see.
            lines.append(f"  people on field   {ppf:.0f} per frame, {churn:.1f} tracks each"
                         f"   (1.0 is one track per player)")
        if self.report is not None:
            r = self.report
            lines.append(f"  agreement         {r.agreement * 100:.1f}% of tracked players hold a person of their own")
            lines.append(f"  coverage          {np.mean([f.on_player for f in r.frames]):.1f} of 22 accounted for")
            lines.append(f"  duplicate / frame {np.mean([f.duplicate for f in r.frames]):.1f}")
            lines.append(f"  stray / frame     {np.mean([f.stray for f in r.frames]):.1f}")
            lines.append(f"  unclaimed / frame {np.mean([f.unclaimed for f in r.frames]):.1f}")
        if self.team_separation:
            lines.append(f"  team separation   {self.team_separation:.0f} Lab units")
        if self.ball is not None:
            lines.append(f"  {self.ball.summary()}")
        if self.markers is not None and self.markers.samples:
            m = self.markers
            lines.append(f"  yards, vs truth   {m.measured:.2f} measured against "
                         f"{m.stated_yards:.0f} stated by the broadcast "
                         f"({m.error_yards:+.2f} yd)")
        lines.append(f"  stages            " + ", ".join(f"{k}:{v}" for k, v in self.stages.items()))
        if self.video:
            lines.append(f"  side by side      {self.video}")
        for p in self.problems:
            lines.append(f"  ! {p}")
        lines.append(f"  took              {self.seconds:.0f}s")
        return "\n".join(lines)


# --------------------------------------------------------------------- stages


def _decode(spec: ClipSpec, log) -> tuple[VideoFrames, float, int]:
    desktop_flow = spec.track.identity_mode == "flow" and os.environ.get("HINDSIGHT_DESKTOP") == "1"
    # A 20-second 1080p play has up to 200 detector frames and another
    # ~60 paint checks. When memory permits, keep that working set so
    # identity and jersey passes do not repeatedly decode the entire GOP.
    budget_mb = 800 if desktop_flow else 256
    if desktop_flow and hasattr(os, "sysconf"):
        try:
            ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
            if ram >= 16 * 1024**3:
                budget_mb = 1664
        except (OSError, ValueError):
            pass
    budget = int(os.environ.get("FOOTBALL_FRAME_CACHE_MB", budget_mb)) * 1024 * 1024
    src = VideoSource(spec.video)
    try:
        fps = spec.fps or src.info.fps
        start, stop = spec.window(src.info.n_frames)
        shared = scanned_pixels(spec.video, start, stop) if desktop_flow else None
        frames = VideoFrames(src, start, stop, spec.step, max_bytes=shared.limit if shared else budget)
        # Prioritize samples reused by the tracker, OCR, paint and export.
        # Sequential discovery still checks the full readable prefix.
        if shared:
            for i in frames.indices:
                if shared.frames[i] is not None:
                    frames._remember(i, shared.frames[i])
        elif desktop_flow:
            reusable = set(_sample_frames(frames.indices, fps))
            reusable.update(frames.indices[::max(1,round(fps/4))])
            reusable.update(frames.indices[::max(1,len(frames)//10)])
            # Keep the original broadcast checks too when the detector and
            # paint samples all fit. Otherwise give precedence to the tracker.
            with_markers = reusable.union(frames.indices[::10])
            if len(with_markers) * src.info.width * src.info.height * 3 <= budget:
                reusable = with_markers
            frames.discover_available(keep=reusable)
        else:
            frames.discover_available()
    except BaseException:
        src.close()
        raise
    log(f"    reading {len(frames)} frames [{start}:{stop}:{spec.step}] at {fps:.2f} fps with a bounded decoded-frame cache")
    return frames, fps, src.info.n_frames


def _sample_frames(ordered, fps, rate=10):
    """Nearest original frame for each replay tick, independent of source frame rate."""
    if fps <= rate or len(ordered) < 2:
        return ordered
    indices = np.rint(np.arange(0, len(ordered), fps / rate)).astype(int)
    return [ordered[i] for i in indices if i < len(ordered)]


def _nearest_boxes(ordered, samples):
    """Propagate exclusion masks only. Never feed these copies to the athlete tracker."""
    if not samples or len(ordered) == len(samples):
        return samples
    keys = sorted(samples)
    index = 0
    result = {}
    for frame in ordered:
        while index + 1 < len(keys) and abs(keys[index+1]-frame) < abs(keys[index]-frame):
            index += 1
        result[frame] = samples[keys[index]]
    return result


def _detect(spec: ClipSpec, frames: dict[int, np.ndarray], out_dir: Path, force: set, log, *, sample=None, publish=None):
    """Boxes per source frame, cached. The expensive stage, so it is cached hardest."""
    cache = out_dir / f"boxes-{spec.key('detect')}.json"
    if cache.exists() and "detect" not in force:
        raw = json.loads(cache.read_text())
        boxes = {int(k): [Detection(frame=int(k), **b) for b in v] for k, v in raw.items()}
        if publish:
            for frame, detections in boxes.items():
                publish(frame, detections)
        log(f"    detections: cached ({sum(len(v) for v in boxes.values())} boxes)")
        return boxes, "cached"

    from .detect.yolo import YoloDetector

    det = YoloDetector(
        weights=spec.detect.weights,
        conf=spec.detect.conf,
        imgsz=spec.detect.imgsz,
        device=spec.detect.device,
        max_players=spec.detect.max_players,
        tiles=spec.detect.tiles,
        tile_overlap=spec.detect.tile_overlap,
        merge_iou=spec.detect.merge_iou,
    )
    boxes: dict[int, list[Detection]] = {}
    t0 = time.time()
    selected = sorted(frames) if sample is None else sample
    batch = 4 if (sample is not None and getattr(det, "device", None) in ("mps", "cuda")
                  and Path(spec.detect.weights).name == "yolo11s.pt" and spec.detect.imgsz <= 1280) else 1
    for n in range(0, len(selected), batch):
        chunk = selected[n:n+batch]
        if batch == 1:
            predictions = [det.detect(chunk[0], frames[chunk[0]])]
        else:
            predictions = det.detect_batch([(i, frames[i]) for i in chunk])
        for i, people in zip(chunk, predictions, strict=True):
            boxes[i] = people
            if publish:
                publish(i, people)
        if n % (batch * 6) == 0:
            log(f"      {len(boxes)}/{len(selected)} frames, {sum(len(v) for v in boxes.values())} boxes, "
                f"{(time.time() - t0) / len(boxes):.2f}s/frame")
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(cache,{
        str(k): [{"x1": d.x1, "y1": d.y1, "x2": d.x2, "y2": d.y2, "score": d.score, "kind": d.kind}
                 for d in v]
        for k, v in boxes.items()
    })
    log(f"    detections: {sum(len(v) for v in boxes.values())} boxes in {time.time() - t0:.0f}s")
    return boxes, "computed"


def _camera_masks(boxes, ordered, fast):
    if isinstance(boxes, DetectionStream):
        return boxes
    masks = {k: [(d.x1, d.y1, d.x2, d.y2) for d in v if not fast or d.score >= .25] for k, v in (boxes or {}).items()}
    return _nearest_boxes(ordered, masks) if fast else masks


def _register(spec: ClipSpec, frames: dict[int, np.ndarray], n_src: int,
              out_dir: Path, force: set, log, boxes=None):
    """A homography per frame: one anchor, read off the paint, then carried by the camera.

    Two steps, and the second is the one that decides whether the output is usable. The
    anchor answers "where is the field" once, from a frame a vision model could read.
    Propagation answers "where is it now" on every other frame, by measuring the camera's
    own motion off the turf with the players masked out.

    Skipping the second step does not produce a slightly worse registration. It produces
    a stationary field under a moving camera, so a player standing still travels several
    yards a second, the tracker's gate breaks, and one man leaves six tracks behind him.
    """
    from .registration.homography import Homography
    from .registration.propagate import PropagatedRegistration
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    ordered = sorted(frames)
    size = frames[ordered[0]].shape[1::-1]
    fast = spec.track.identity_mode == "flow"
    skip_motion = Event()

    def motion(images, mask):
        # Camera motion is relative to the first pixel frame. No absolute
        # field scale or yard line number is needed until the two solves join.
        prop = PropagatedRegistration(
            base=Homography(np.eye(3)), anchor_frame=ordered[0], image_size=size,
            min_inliers=spec.register.min_inliers, horizon_frac=spec.register.horizon_frac,
            mask_boxes=mask, motion_width=1440 if fast else None)
        prop.build(_FrameBag(images, skip_motion), ordered[0], ordered[-1]+1, spec.step, parallel=stream)
        return prop

    def concurrent_motion():
        if isinstance(frames, ScanPixels) and frames.keep is None:
            return motion(frames, boxes.motion)
        if isinstance(frames, VideoFrames) and len(frames.cache) == len(frames):
            return motion(dict(frames.cache), boxes.motion)
        with VideoSource(spec.video) as decoder:
            images = VideoFrames(decoder, ordered[0], ordered[-1]+1, max_bytes=1)
            return motion(images, boxes.motion)

    stream = isinstance(boxes, DetectionStream)
    bands = {}
    if stream:
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="hindsight-motion") as pool:
            moving = pool.submit(concurrent_motion)
            try:
                resolved = _anchor(spec, frames, n_src, out_dir, force, log, boxes=boxes)
                # Finish all real detector samples for the film overlay, but
                # there is no world transform to propagate if calibration failed.
                if resolved[0] is None:
                    skip_motion.set()
                elif (fast and spec.register.resnap and not resolved[2].endswith("-end")
                      and isinstance(frames, ScanPixels) and frames.block is not None
                      and os.getenv("HINDSIGHT_PREFETCH_PAINT", "1") != "0"):
                    # The exact paint masks need no camera transform. Only the
                    # immutable upload buffer may be read off the decoder thread.
                    stride = max(1, round(frames.fps / 4))
                    keys = ordered[::stride]
                    if keys[-1] != ordered[-1]:
                        keys.append(ordered[-1])
                    area = size[0]*size[1]
                    free = frames.limit - 3*area*len(ordered)
                    if stride > 1 and len(keys)*area <= min(96*1024**2, free):
                        from .registration.vision import _alignment_band
                        def band(k):
                            return _alignment_band(frames[k])
                        bands = {k: pool.submit(band, k) for k in keys}
                boxes.finish()  # Progress, cancellation and failure stay on the owner.
            except BaseException:
                skip_motion.set()
                boxes.stopped.set()
                raise
    else:
        resolved = _anchor(spec, frames, n_src, out_dir, force, log, boxes=boxes)

    base, field_spec, stage, problems = resolved
    if base is None or not spec.register.propagate:
        return base, field_spec, stage, problems, None
    anchor = min(ordered, key=lambda k: abs(k-spec.read_frame(n_src)))
    log("    camera motion: following field geometry across the clip")
    prop = moving.result() if stream else motion(frames, _camera_masks(boxes, ordered, fast))
    prop.place_on_field(base, anchor, field_spec)
    rep = prop.report
    log(f"    propagation: {rep.summary()}")
    if spec.register.resnap and not stage.endswith("-end"):
        log("    field marks: rechecking geometry against visible yard markings")
        if spec.track.identity_mode == "flow":
            # All source frames have camera motion. Fit painted lines at 4 Hz
            # and blend the residual correction on the moving ground plane.
            if isinstance(frames, ScanPixels):
                hz = frames.fps
            elif isinstance(frames, VideoFrames):
                hz = spec.fps or frames.source.info.fps
            else:
                with VideoSource(spec.video) as source:
                    hz = spec.fps or source.info.fps
            warmed = {k: task.result() for k, task in bands.items() if task.exception() is None}
            bands.clear()
            prop.resnap(frames, field_spec, log=log, stride=max(1, round(hz/4)),
                        **({"paint_bands": warmed} if warmed else {}))
        else:
            prop.resnap(frames, field_spec, log=log)
    if rep.coverage < 0.9:
        problems.append(f"camera motion only solved on {rep.coverage * 100:.0f}% of frames")
    return base, field_spec, stage, problems, prop


def _scan_frames(spec: ClipSpec, frames, n_src: int) -> list[int]:
    """Frames to try registering on, best guess first, spread across the window."""
    if spec.register.scan_frames <= 0:
        return []
    ordered = sorted(frames)
    if not ordered:
        return []
    mid = spec.read_frame(n_src)
    rest = ordered[::max(1, len(ordered) // spec.register.scan_frames)]
    seen, out = set(), []
    for f in [min(ordered, key=lambda k: abs(k - mid)), *rest]:
        if f not in seen:
            seen.add(f)
            out.append(f)
    return out[: spec.register.scan_frames + 1]


def _anchor(spec: ClipSpec, frames, n_src: int, out_dir: Path, force: set, log,boxes=None):
    """The one frame whose field position is established, and how."""
    from .registration.homography import Homography
    from .registration import vision

    if spec.register.mode == "pinned" and spec.register.homography:
        H = Homography(np.array(spec.register.homography, dtype=float))
        sp = vision.spec_for(spec.register.level or "unclear")
        log(f"    anchor: pinned ({sp.name}, frame {spec.read_frame(n_src)})")
        return H, sp, "pinned", []

    cache = out_dir / f"registration-{spec.key('register')}.json"
    if cache.exists() and "register" not in force:
        d = json.loads(cache.read_text())
        H = Homography(np.array(d["H"], dtype=float))
        sp = vision.spec_for(d.get("level", "unclear"))
        if d.get("frame") is not None:
            spec.register.frame=int(d["frame"])
        log(f"    anchor: cached ({sp.name}, frame {d.get('frame')})")
        stage = "cached-end" if (d.get("automaticEvidence") or {}).get("method") == "end view" else "cached"
        return H, sp, stage, list(d.get("problems", []))

    # Several frames, and the best one wins on a number rather than on the first that
    # does not obviously fail. A reading varies run to run — the same frame gave 14, 19
    # and 20 correspondences on three consecutive asks — so "the first fit that passed"
    # is a coin toss dressed as a decision. Paint alignment is an objective score that
    # needs no ground truth, so the loop can just take the highest.
    # Scan the window rather than trusting one frame. A broadcast clip is a sequence of
    # very different pictures — a wide shot with four numbers legible, a tight shot with
    # none, a replay wipe — and which of them the middle of the window happens to land on
    # is luck. Reading several and keeping the best by paint alignment turns that luck
    # into a search, and it is cached, so a clip pays for it once.
    wanted = spec.register.candidate_frames or _scan_frames(spec, frames, n_src)
    tried: list[str] = []
    best = None
    tried_paint=False
    if spec.track.identity_mode == "flow" and boxes:
        # The deterministic paint solver requires repeated number readings and
        # a checked fit. Avoid a full vision-model pass when that already succeeds.
        from .registration.paint_auto import calibrate
        if isinstance(frames, ScanPixels):
            fps = frames.fps
        elif isinstance(frames, VideoFrames):
            fps = spec.fps or frames.source.info.fps
        else:
            with VideoSource(spec.video) as source:
                fps = spec.fps or source.info.fps
        rects = _camera_masks(boxes, sorted(frames), True)
        log("    anchor: checking field numbers against the painted lines")
        try:
            paint = calibrate(frames, rects, fps=fps, quick=not wanted and spec.register.scan_frames == 0,
                              cache_dir=out_dir/"paint-ocr", level=spec.register.level, log=log)
        except (ValueError, OSError, np.linalg.LinAlgError) as error:
            log(f"    automatic paint read unavailable: {error}")
            paint = None
        if paint is None:
            # The sideline or the far numeral row may be cropped. A repeated
            # hash grid can recover depth independently of either boundary.
            from .registration import stripe_grid
            try:
                paint = stripe_grid.calibrate(frames, rects, fps=fps,
                                              cache_dir=out_dir/"paint-ocr",
                                              level=spec.register.level, log=log)
            except (ValueError, OSError, np.linalg.LinAlgError) as error:
                log(f"    automatic stripe grid unavailable: {error}")
        if paint is None:
            from .registration import end_view
            try:
                paint = end_view.calibrate(frames, fps, spec.register.level, log)
            except (ValueError, np.linalg.LinAlgError) as error:
                log(f"    goal-facing fit unavailable: {error}")
        if paint and paint.paint >= spec.register.min_paint:
            best = (paint.paint, paint, paint.frame)
            wanted = []
    if not wanted and best is None and spec.register.scan_frames == 0:
        tried.append("The fast scan could not verify the field markings. "
                     "Choose Analyze on this clip for a deeper local search.")
    if wanted and isinstance(boxes, DetectionStream):
        # Finish the detector before allowing a large fallback vision model
        # onto the same device. The fallback uses the real sparse samples.
        boxes, _ = boxes.finish()
    for fi in wanted:
        img = frames.get(fi)
        if img is None:
            if not frames:
                break
            fi = min(frames, key=lambda k: abs(k - fi))
            img = frames[fi]
        log(f"    anchor: reading frame {fi} with the vision model...")
        kw = {"model": spec.register.model} if spec.register.model else {}
        auto = vision.auto_register(img, verify=False, **kw)
        if spec.track.identity_mode in ("flow", "sam2") and not tried_paint and (
                auto.homography is None or not np.isfinite(auto.paint) or auto.paint<spec.register.min_paint):
            tried_paint=True
            from .registration.paint_auto import calibrate
            source=VideoSource(spec.video);fps=spec.fps or source.info.fps;source.close()
            rects={f:[[d.x1,d.y1,d.x2,d.y2] for d in ds] for f,ds in (boxes or {}).items()}
            hint=spec.register.level or (getattr(auto.reading,"level",None) if auto.reading else None)
            fallback=None
            if spec.track.identity_mode!="flow" or (hint and hint!=spec.register.level):
                fallback=calibrate(frames,rects,fps=fps,cache_dir=out_dir/"paint-ocr",level=hint,log=log)
            if fallback is None:
                from .registration.word_calibration import calibrate as word_calibrate
                fallback=word_calibrate(frames,rects,fps=fps,cache_dir=out_dir/"paint-ocr",level=hint,log=log)
            if fallback:
                auto=fallback;fi=fallback.frame
        log(f"      {auto.summary()}")
        if auto.homography is None:
            tried.append(f"frame {fi}: {auto.summary()}")
            continue
        score = auto.paint
        if score != score:
            score = -1.0
        if best is None or score > best[0]:
            best = (score, auto, fi)
        if score >= spec.register.min_paint:
            break

    if best is None or best[0] < spec.register.min_paint:
        if best is not None:
            tried.append(f"best attempt (frame {best[2]}) aligned to the paint at only "
                         f"{best[0]:.2f}x; {spec.register.min_paint:.2f} is the bar")
        return None, fieldmod.NFL, "failed", tried

    score, auto, fi = best
    spec.register.frame=fi
    cache.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(cache,{
        "H": auto.homography.H.tolist(), "level": auto.reading.level,
        "frame": fi, "paint": score, "problems": auto.problems,
        "correspondences": len(auto.correspondences),
        "automaticEvidence":getattr(auto,"evidence",None),
    })
    log(f"    anchor: fitted on frame {fi} — {auto.summary()}")
    stage = "computed-end" if (getattr(auto, "evidence", None) or {}).get("method") == "end view" else "computed"
    return auto.homography, auto.spec, stage, list(auto.problems)


class _FrameBag:
    """Already-decoded frames, wearing a VideoSource's ``frames()`` method.

    Propagation wants a video source; the renderer has the frames in memory already and
    decoding them twice costs a minute per clip for nothing.
    """

    def __init__(self, frames: dict[int, np.ndarray], stop_event=None):
        self._f = frames
        self._stop = stop_event

    def frames(self, start: int, stop: int, step: int = 1):
        for i in sorted(self._f):
            if self._stop is not None and self._stop.is_set():
                return
            if start <= i < stop and (i - start) % step == 0:
                yield i, self._f[i]


def _label_kits(spec: ClipSpec, frames, boxes, log) -> float:
    """Put a team on every detection, before tracking, so the tracker can use it.

    The same clustering that names the sides afterwards, run early and on detections
    rather than tracks. It is cruder — a detection votes once and there is no pooling
    across a play to steady it — and it is not what the output's team labels come from.
    Its only job is to make two crossing players distinguishable to the matcher, which
    distance alone cannot do.
    """
    from .detect.color import cluster_teams, separation, kit_color

    samples, index = {}, []
    for fi, dets in boxes.items():
        img = frames.get(fi)
        if img is None:
            continue
        for k, d in enumerate(dets):
            c = kit_color(img, d)
            if c is None:
                continue
            key = f"{fi}:{k}"
            samples[key] = [c[1:] if spec.track.chroma_only else c]
            index.append((fi, k, key))
    if len(samples) < 2:
        return 0.0
    assign, centres = cluster_teams(samples, k=spec.track.team_clusters)
    sizes = {c: sum(1 for v in assign.values() if v == c) for c in set(assign.values())}
    ranked = sorted(sizes, key=lambda c: -float(centres[c][0]))
    naming = {c: n for c, n in zip(ranked, ["kitA", "kitB", "kitC"])}
    for fi, k, key in index:
        distances = np.sort(np.linalg.norm(centres - samples[key][0], axis=1))
        # An ambiguous torso (often two overlapping players) must not repeatedly
        # change the online track's identity vote.
        certain = len(distances) > 1 and distances[1] - distances[0] > 20
        boxes[fi][k].team = naming.get(assign.get(key)) if certain else None
    sep = separation(np.array([centres[c] for c in ranked[:2]])) if len(ranked) >= 2 else 0.0
    log(f"    kits before tracking: {dict((naming[c], sizes[c]) for c in ranked)}, "
        f"separation {sep:.0f} Lab units")
    return sep


def _teams(spec: ClipSpec, track: PlayTrack, frames, rects, reg, fps: float,
           offset: int, log) -> float:
    """Split the tracked players into two sides by the colour of their kit.

    Done here, after tracking and after the furniture has been thrown out, and that
    ordering is the whole thing. Clustering raw detections instead puts the entire
    Northwestern bench into the sample — thirty people in one kit, standing in a row,
    outnumbering the players — and k-means obligingly separates *crowd from field* and
    reports 90 Lab units of separation for it. The number looked like a triumph and the
    overlay showed one team.

    Clustering tracks fixes it twice over. The bench is already gone, and a track votes
    once however many frames it was seen in, so a lineman held in shot for the whole play
    does not outvote a receiver who ran out of frame.

    Initial kit centres provide a prior; a temporal median of exclusive jersey/pants
    crops can correct a track that switched people, while capacity bounds prevent a
    crowded frame inventing a thirteenth player on one side.
    """
    from .detect.color import cluster_teams, separation, kit_color
    from .detect import Detection

    samples: dict[str, list] = {}
    observations = [{} for _ in track.frames]
    for frame_index, f in enumerate(track.frames):
        src = int(round(f.t * fps)) + offset
        img = frames.get(src)
        boxes = rects.get(src)
        if img is None or not boxes:
            continue
        h = reg.at(src)
        if h is None or not f.players:
            continue
        ids = list(f.players)
        px = np.atleast_2d(h.to_image([[f.players[i].x, f.players[i].y] for i in ids]))
        matched, _, _ = verifymod.assign(px, boxes)
        for index, box_index in matched.items():
            pid, p = ids[index], px[index]
            if not np.isfinite(p).all():
                continue
            # The box this player is standing in, if any. A position that reprojects onto
            # nobody has no kit to read, and guessing from the grass underneath is worse
            # than not voting.
            hit = boxes[box_index]
            d = Detection(frame=src, x1=hit[0], y1=hit[1], x2=hit[2], y2=hit[3])
            c = kit_color(img, d)
            if c is None:
                continue
            c = c[1:] if spec.track.chroma_only else c
            observations[frame_index][pid] = c
            # Establish a kit from the first clean second, before tackles and
            # crossing opponents contaminate a long track's pooled crop.
            if len(samples.setdefault(pid, [])) < 10:
                samples[pid].append(c)

    if len(samples) < 2:
        log("    teams: not enough torso samples to split")
        return 0.0

    assign, centres = cluster_teams(samples, k=spec.track.team_clusters)
    sizes = {c: sum(1 for v in assign.values() if v == c) for c in set(assign.values())}
    ranked = sorted(sizes, key=lambda c: -float(centres[c][0]))
    from .teams import constrained_teams, split_team_changes

    full = None
    if spec.track.full_roster_frame is not None:
        full = min(range(len(track.frames)), key=lambda i: abs(
            track.frames[i].t * fps + offset - spec.track.full_roster_frame))
    probabilities = {}
    for pid, colors in samples.items():
        representative = np.median(colors, axis=0)
        dist = np.array([np.linalg.norm(representative - centres[c]) for c in ranked[:2]])
        likelihood = np.exp(-dist ** 2 / (2 * 35 ** 2))
        probabilities[pid] = likelihood / max(float(likelihood.sum()), 1e-12)
    labels = constrained_teams(probabilities, [f.players for f in track.frames],
                               capacity=spec.track.max_team_players, full_frame=full)
    labels_by_frame = []
    for fi, f in enumerate(track.frames):
        current = {}
        for pid in f.players:
            nearby = [observations[j][pid]
                      for j in range(max(0, fi-2), min(len(track.frames), fi+3))
                      if pid in observations[j]]
            prior = np.array([.8, .2] if labels.get(pid) == "teamA" else
                             [.2, .8] if labels.get(pid) == "teamB" else [.5, .5])
            if nearby:
                color = np.median(nearby, axis=0)
                dist = np.array([np.linalg.norm(color-centres[c]) for c in ranked[:2]])
                likelihood = np.exp(-dist ** 2 / (2 * 35 ** 2))
                likelihood /= max(float(likelihood.sum()), 1e-12)
                current[pid] = .9 * likelihood + .1 * prior
            else:
                current[pid] = prior
        labels_by_frame.append(constrained_teams(
            current, [f.players], capacity=spec.track.max_team_players,
            full_frame=0 if fi == full else None))
    splits = split_team_changes(track, labels_by_frame)
    track.meta["teams"] = {
        "method": "exclusive torso/pants matches, temporal median, per-frame roster constraints",
        "identity_splits_from_jersey_conflict": splits,
        "max_players_per_team": spec.track.max_team_players,
        "full_roster_source_frame": spec.track.full_roster_frame,
        "equal_counts_required_only_at_full_roster_frame": full is not None,
        "unknown_identities": sum(p.team == "unknown" for p in track.roster.values()),
    }

    # The separation that matters is between the two *teams*. Taking the closest of all
    # three pairs reports how near the officials sit to a kit, which is not the question.
    sep = separation(np.array([centres[c] for c in ranked[:2]])) if len(ranked) >= 2 else 0.0
    maxima = {team: max(sum(track.roster[p].team == team for p in f.players)
                        for f in track.frames) for team in ("teamA", "teamB")}
    log(f"    teams: max simultaneous {maxima}, {splits} jersey changes split, "
        f"separation {sep:.0f} Lab units")
    return sep


def _ball_boxes(model, image, spec: ClipSpec):
    """Every sports-ball box in one frame, over overlapping crops.

    The same trick ``detect.yolo._tiled`` uses for far-hash players, and for the
    same reason one step further: a football is the smallest thing on the field.
    Un-tiled on the reference clip the generic class finds it on 3 frames of 65.

    No merging of duplicates across overlaps, deliberately — the ball tracker
    downstream takes a list of candidates per frame and picks the one that moves
    like a ball, so a few extra candidates cost it nothing and a missed one costs
    the throw instant.
    """
    n = max(1, int(spec.track.ball_tiles))
    kw = dict(conf=spec.track.ball_conf, imgsz=spec.track.ball_imgsz,
              classes=[spec.track.ball_class], verbose=False)
    h, w = image.shape[:2]
    out = []

    def run(crop, dx, dy):
        res = model.predict(crop, **kw)[0]
        if res.boxes is None or not len(res.boxes):
            return
        for (x1, y1, x2, y2), c in zip(res.boxes.xyxy.cpu().numpy(),
                                       res.boxes.conf.cpu().numpy()):
            out.append(((float(x1) + dx, float(y1) + dy,
                         float(x2) + dx, float(y2) + dy), float(c)))

    run(image, 0.0, 0.0)
    if n > 1:
        tw, th = w / n, h / n
        ox, oy = tw * spec.detect.tile_overlap, th * spec.detect.tile_overlap
        for r in range(n):
            for c in range(n):
                x0, y0 = int(max(0, c * tw - ox)), int(max(0, r * th - oy))
                x1, y1 = int(min(w, (c + 1) * tw + ox)), int(min(h, (r + 1) * th + oy))
                if x1 - x0 >= 32 and y1 - y0 >= 32:
                    run(image[y0:y1, x0:x1], x0, y0)
    return out


def _drop_static_candidates(cand: dict, log, radius: float = 1.5,
                            min_frames: int = 8) -> dict:
    """Throw away ball candidates that sit in one place all play.

    The generic sports-ball class has an easy wrong answer on a televised game: the
    down-and-distance graphic is rendered onto the field near the line of scrimmage,
    it is about the right shape, and it is in every frame. Tiling the detector made
    it nine times better at finding it — 3 candidates became 27, and the resulting
    "ball" travelled 2.4 yards in 2.6 seconds.

    A football is the one object on the field guaranteed to move. So a cluster of
    candidates that appears at the same field position across a large part of the
    play is furniture, whatever the detector's confidence, and dropping it lets the
    tracker consider whatever else was found. This is a filter on persistence and
    not on appearance: it has no opinion about what the thing is, only that a ball
    does not spend a play standing still.
    """
    points = [(t, x, y) for t, got in cand.items() for (x, y, _c) in got]
    if len(points) < min_frames:
        return cand

    static: list[tuple[float, float]] = []
    used = [False] * len(points)
    for i, (_t, x, y) in enumerate(points):
        if used[i]:
            continue
        members = [j for j, (_tj, xj, yj) in enumerate(points)
                   if not used[j] and np.hypot(xj - x, yj - y) <= radius]
        frames_seen = {points[j][0] for j in members}
        if len(frames_seen) >= min_frames:
            for j in members:
                used[j] = True
            cx = float(np.mean([points[j][1] for j in members]))
            cy = float(np.mean([points[j][2] for j in members]))
            static.append((cx, cy))

    if not static:
        return cand

    out, dropped = {}, 0
    for t, got in cand.items():
        keep = []
        for (x, y, c) in got:
            if any(np.hypot(x - sx, y - sy) <= radius for sx, sy in static):
                dropped += 1
            else:
                keep.append((x, y, c))
        out[t] = keep
    log(f"    dropped {dropped} static ball candidates at "
        + ", ".join(f"({sx:.0f}, {sy:.0f})" for sx, sy in static[:3])
        + " — a ball does not stand still")
    return out


_FATAL_FIT = re.compile(
    r"collinear|folded|not enough to fix scale|no registration|self-crossing|field markings disagree with camera placement",
    re.I,
)
"""Problems that mean the coordinates are not coordinates. These are the checks'
own words; matching on them rather than restructuring vision.py's warning lists,
because the wording is the thing a person reads and it should stay one string."""


MIN_BALL_TRAVEL = 10.0
"""Yards a real ball covers in a play, at the very least. Below this the track is
of something that does not move, which on a televised game means a graphic."""


def _pass_during_drift(paint_audit, hypothesis, minimum):
    """Withhold a flight reconstructed inside consecutive failed camera checks.

    One missing paint sample during a zoom is inconclusive. Require measured
    disagreement on both sides of a release or arrival before vetoing it.
    """
    checks = sorted((int(k), value) for k, value in paint_audit.items())
    for (a, left), (b, right) in zip(checks, checks[1:]):
        if left is None or right is None or max(left, right) >= minimum:
            continue
        if any(a <= hypothesis[key] <= b for key in ("throwFrame", "catchFrame")):
            return True
    return False


def registration_verdict(problems, stage) -> dict:
    """Whether anything in this file is a coordinate, and why not when it is not.

    Pulled out of ``render`` so it can be tested: the rest of that function needs a
    video, a detector and a vision model, so the one line deciding whether a play's
    numbers mean anything had no test at all. It is matched on the checks' own
    wording rather than a structured flag, which makes the pairing of wording and
    match something that has to be kept together — see test_prepare.
    """
    return {
        "stage": stage,
        "trustworthy": not any(_FATAL_FIT.search(p) for p in problems),
        "note": (
            "A homography can fit its own points perfectly and still place the "
            "field a hundred yards away. Read render_problems before believing a "
            "single coordinate in this file."
        ),
    }


def _merge_ball(track: PlayTrack, ball, log) -> None:
    """Put the tracked ball on the frames, and say how much of it was seen.

    It was previously computed and used only to badge the side-by-side video, so
    track.json came out with no ball however well the ball had been tracked —
    and everything downstream that needs one (possession, the passer, the throw,
    the targeted receiver) had nothing to work with and no way to tell whether
    that was because the ball was untracked or because the merge was missing.

    Coasted samples are written as well as detected ones, because a ball between
    two sightings really was somewhere between them. Which of the three a given
    frame got is on the sample itself, in ``Ball.source`` — the ball's answer to a
    player's ``o_source`` — and the proportions are summarised in meta as well, so
    a reader who wants the shape of the whole track does not have to walk it. A
    reader who checks neither is trusting a 5%-measured ball as though it were a
    100%-measured one.
    """
    counts = ball.counts()
    written = 0
    for f in track.frames:
        s = ball.at(f.t)
        f.ball = None
        if s is None or s.source == "none":
            continue
        f.ball = Ball(x=float(s.x), y=float(s.y), source=s.source)
        written += 1

    measured = counts.get("detected", 0)
    total = len(ball.samples) or 1

    # How far it actually went. A detection rate says how often something was found
    # and nothing at all about whether that something was a football: on the
    # reference clip, tiling raised the rate from 5% to 42% by finding the
    # down-and-distance graphic, which sits on the field near the line of scrimmage
    # and never moves. A ball that travels two yards in a whole play is furniture.
    positions = [(f.t, f.ball.x, f.ball.y) for f in track.frames if f.ball is not None]
    span = 0.0
    if len(positions) >= 2:
        xs = [p[1] for p in positions]
        ys = [p[2] for p in positions]
        span = float(np.hypot(max(xs) - min(xs), max(ys) - min(ys)))

    track.meta["ball"] = {
        "frames_with_a_position": written,
        "frames_total": len(track.frames),
        "by_source": counts,
        "measured_fraction": round(measured / total, 3),
        "travelled_yards": round(span, 2),
        "method": ball.method or "learned detector and/or carrier attribution",
        "consistency": ball.consistency,
        "image_observations": {str(k): v for k, v in ball.image_observations.items()},
        "visible_source_frames": len(ball.image_observations),
        "flight_projection": "ground-plane projection of image sightings; altitude is not recovered",
        "note": (
            "A football in a wide broadcast shot is a few pixels and is behind "
            "somebody most of the play. Read measured_fraction AND travelled_yards "
            "before trusting any possession, passer or throw derived from this: a "
            "high detection rate on a static object is a confident wrong answer, "
            "and the generic sports-ball class finds broadcast graphics."
        ),
    }
    log(f"    ball merged onto {written}/{len(track.frames)} frames "
        f"({100 * measured / total:.0f}% seen, visible span {span:.1f} yd)")


def _carrier(spec: ClipSpec, track: PlayTrack, log):
    """Where the ball is because somebody is holding it, rather than because it was seen.

    No pixels and no detector. The ball is within a yard of a player on 83% of
    frames and airborne for about a second a play, so for most of a play finding it
    is a question of which tracked man has it — see carrier.py.
    """
    if not spec.track.carrier:
        return {}
    try:
        model = carriermod.load(spec.track.carrier_weights)
    except ImportError:
        log("    optional carrier classifier unavailable; continuing with visible-ball evidence")
        return {}
    if model is None:
        log(f"    no carrier model at {spec.track.carrier_weights} "
            f"— the ball will come from the detector alone")
        return {}
    xy, conf = carriermod.carrier_by_t(track, model)
    if xy:
        log(f"    carrier: {len(xy)}/{len(track.frames)} frames attributed "
            f"({100 * len(xy) / max(len(track.frames), 1):.0f}%), "
            f"median confidence {np.median(list(conf.values())):.2f}")
    else:
        log("    carrier: nobody held it with enough confidence on any frame")
    return xy


def _flight(video, start, stop, masks, registration, fps, pixels=None):
    from .ball_motion import detect
    audit = {}
    if pixels is not None:
        return detect(pixels, masks, registration, fps, audit=audit), audit
    with VideoSource(video) as source:
        # This scan uses each frame exactly once. Do not contend for the
        # player's LRU, share its decoder or hold a second HD clip in memory.
        images = VideoFrames(source, start, stop, max_bytes=1)
        return detect(images, masks, registration, fps, audit=audit), audit


def _ball(spec: ClipSpec, track: PlayTrack, frames, reg, fps, offset: int, log,
          rects=None, flight=None):
    """The ball: a sighting where there is one, the man holding it where there is not."""
    carrier_xy = _carrier(spec, track, log)

    players: dict[float, np.ndarray] = {}
    for f in track.frames:
        players[round(f.t, 3)] = (np.array([[p.x, p.y] for p in f.players.values()])
                                  if f.players else np.zeros((0, 2)))

    cand: dict[float, list] = {}
    if spec.track.ball:
        cand = _ball_candidates(spec, track, frames, reg, fps, offset, log)

    observations = {}
    if spec.track.ball_motion:
        from .ball_motion import detect, unique_sightings

        motion_audit = {}
        if flight is not None:
            flights, motion_audit = flight.result()
        else:
            flights = detect(frames, rects or {}, reg, fps, audit=motion_audit)
        observations = unique_sightings(flights, motion_audit)
        log(f"    motion ball: {len(flights)} flights, {len(observations)} visible source frames")
        # A confirmed flight's own pixels take precedence over an unvalidated
        # learned candidate. Keep missing portions unknown, including after catch.
        if observations:
            bt = ballmod.BallTrack(image_observations=observations,
                                   method="isolated colour or moving silhouette, camera-compensated flight")
            # Occlusion inside a flight is not possession. Between distinct
            # flights (e.g. shotgun snap and pass), keep carrier evidence.
            airborne = [(group[0].frame, group[-1].frame) for group in flights if group]
            for f in track.frames:
                src = int(round(f.t * fps)) + offset
                point = observations.get(src)
                if point:
                    x, y = point["field"]
                    bt.samples.append(ballmod.BallSample(f.t, x, y, "detected", point["confidence"]))
                elif f.t in carrier_xy and not any(a <= src <= b for a,b in airborne):
                    x,y=carrier_xy[f.t]
                    bt.samples.append(ballmod.BallSample(f.t,x,y,"carrier"))
                else:
                    bt.samples.append(ballmod.BallSample(f.t, float("nan"), float("nan"), "none"))
            checked = ballmod.reconcile([f.t for f in track.frames], bt.samples, max_speed=40.)
            checked.image_observations = observations
            checked.method = bt.method
            checked.consistency["imageMotion"] = motion_audit
            log(f"    ball consistency: {len(checked.consistency['rejectedObservations'])} grid guesses rejected; {checked.consistency['interpolatedFrames']} gaps revised")
            log(f"    {checked.summary()}")
            return checked

    if not cand and not carrier_xy:
        return None

    bt = ballmod.track_ball([round(f.t, 3) for f in track.frames], cand,
                            players_by_t=players, carrier_by_t=carrier_xy)
    log(f"    ball consistency: {len(bt.consistency['rejectedObservations'])} guesses rejected; {bt.consistency['interpolatedFrames']} gaps revised")
    log(f"    {bt.summary()}")
    return bt


def _ball_candidates(spec: ClipSpec, track: PlayTrack, frames, reg, fps, offset: int, log):
    """Sightings from the detector, gated to the field and to a player."""
    try:
        from ultralytics import YOLO
    except ImportError:
        return {}
    model = YOLO(spec.track.ball_weights or spec.detect.weights)
    cand: dict[float, list] = {}
    seen = 0
    for f in track.frames:
        src = int(round(f.t * fps)) + offset
        img = frames.get(src)
        key = round(f.t, 3)
        if img is None:
            continue
        boxes = _ball_boxes(model, img, spec)
        seen += bool(boxes)
        got = []
        for (x1, y1, x2, y2), c in boxes:
            pt = np.atleast_2d(reg.to_field(src, [[(x1 + x2) / 2, (y1 + y2) / 2]], height_yards=1.0))[0]
            if np.isfinite(pt).all():
                got.append((float(pt[0]), float(pt[1]), float(c)))
        cand[key] = got
    log(f"    ball candidates on {seen}/{len(track.frames)} frames "
        f"({spec.track.ball_tiles}x{spec.track.ball_tiles} tiles, "
        f"conf {spec.track.ball_conf}, imgsz {spec.track.ball_imgsz}, "
        f"{'fine-tuned weights' if spec.track.ball_weights else 'generic sports-ball class'})")
    return _drop_static_candidates(cand, log)


# ------------------------------------------------------------------ the thing


class _Static:
    """One homography, presented as the per-frame protocol everything else expects."""

    def __init__(self, H, spec: fieldmod.FieldSpec, image_size):
        self._H, self.spec, self.image_size = H, spec, image_size

    def at(self, frame_index: int):
        return self._H

    def to_field(self, frame_index: int, image_pts, height_yards: float = 0.0):
        from .registration.camera import ground_points_with_height

        if self._H is None:
            return np.full((len(np.atleast_2d(image_pts)), 2), np.nan)
        return ground_points_with_height(
            self._H, image_pts, height_yards=height_yards, image_size=self.image_size
        )


class _ByWindowIndex:
    """A source-frame-keyed registration, addressed by position in the decoded window.

    The pipeline counts frames from zero; the registration knows them by their index in
    the file. Keeping the translation in one small adapter is what lets a static
    homography and a propagated one be the same thing to everything downstream.
    """

    def __init__(self, reg, ordered: list[int]):
        self._r, self._o = reg, ordered
        self.spec = reg.spec
        self.image_size = reg.image_size

    def _src(self, i: int) -> int:
        return self._o[i] if 0 <= i < len(self._o) else -1

    def at(self, i: int):
        return self._r.at(self._src(i))

    def to_field(self, i: int, pts, height_yards: float = 0.0):
        return self._r.to_field(self._src(i), pts, height_yards=height_yards)


class _ByTime:
    """The registration addressed by contract time, which is what the checker has.

    ``verify`` holds a :class:`PlayTrack`, and a PlayTrack knows seconds from the snap,
    not frames. Translating here rather than inside verify keeps the one place that knows
    the clock — snap frame plus frame rate — next to the spec that sets it.
    """

    def __init__(self, reg, fps: float, offset: int):
        self._r, self._fps, self._off = reg, fps, offset
        self.spec = reg.spec
        self.image_size = reg.image_size

    def _src(self, t: float) -> int:
        return int(round(t * self._fps)) + self._off

    def at(self, src: int):
        return self._r.at(src)

    def to_image(self, t: float, field_pts):
        h = self._r.at(self._src(t))
        if h is None:
            return np.full((len(np.atleast_2d(field_pts)), 2), np.nan)
        return h.to_image(field_pts)

    def to_field(self, src: int, pts, height_yards: float = 0.0):
        return self._r.to_field(src, pts, height_yards=height_yards)


def render(spec: ClipSpec, root: Path = RUN_DIR, force=(), log=print) -> RenderResult:
    """Run one clip all the way to the two-panel video."""
    t0 = time.time()
    force = set(force)
    out_dir = spec.run_dir(root)
    out_dir.mkdir(parents=True, exist_ok=True)
    res = RenderResult(spec=spec, out_dir=out_dir)
    log(f"  {spec.name}: {spec.title or Path(spec.video).name}")

    if spec.step != 1:
        # Everything downstream turns a contract time into a source frame with
        # t * fps + snap, which is only a frame index when every frame was decoded.
        # Rather than half-support a decimated window, say so.
        res.problems.append(f"step={spec.step} is not supported by the renderer; use step 1")
        return res

    start = time.perf_counter()
    frames, fps, n_src = _decode(spec, log)
    res.timings["decode"] = round(time.perf_counter() - start, 3)
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=4, thread_name_prefix="hindsight-analysis") as pool:
            return _render_frames(spec, frames, fps, n_src, out_dir, res, t0, force, log, pool)
    finally:
        if hasattr(frames, "close"):
            frames.close()


class _ScanWork:
    '''Overlap a short upload's first pass with decoding and cut detection.

    The shot scan remains authoritative. No candidate is visible to the
    application until the window, sampling rate and configuration agree.
    '''
    def __init__(self, spec, source):
        from tempfile import TemporaryDirectory
        from concurrent.futures import ThreadPoolExecutor
        self.temp = TemporaryDirectory(prefix="hindsight-scan-")
        self.pool = ThreadPoolExecutor(3, thread_name_prefix="hindsight-scan")
        self.spec = spec
        self.keys = (spec.key("detect"), spec.key("register"))
        self.source = source
        self.messages = []
        self.started = time.perf_counter()
        self.task = self.pool.submit(_streamed, spec, source, len(source), source.fps,
            Path(self.temp.name), set(), self.messages.append, self.pool, source)

    def close(self):
        self.pool.shutdown(wait=True, cancel_futures=True)
        self.temp.cleanup()

    def take(self, spec, fps, out_dir, log):
        from .storage import atomic_json
        if (self.source.fps != fps or len(self.source.frames) != len(self.source)
                or self.keys != (spec.key("detect"), spec.key("register"))):
            return None
        try:
            result = self.task.result()
        except Exception as exc:
            log(f"    initial scan unavailable ({type(exc).__name__}), using normal analysis")
            return None
        for message in self.messages:
            log(message)
        for stem, key in zip(("boxes", "registration"), self.keys):
            artifact = Path(self.temp.name) / f"{stem}-{key}.json"
            if artifact.is_file():
                atomic_json(out_dir / artifact.name, json.loads(artifact.read_text(encoding="utf-8")))
        spec.register.frame = self.spec.register.frame
        return result


def _streamed(spec, frames, n_src, fps, out_dir, force, log, pool, shared):
    ordered = sorted(frames)
    sample = _sample_frames(ordered, fps)
    prep_jobs = []
    from copy import deepcopy
    detector_spec = deepcopy(spec)
    pixels = shared if shared is not None else {i:frames.cache[i] for i in sample if i in frames.cache}
    prepare_samples = (pool and len(pixels) == len(sample) and os.getenv("HINDSIGHT_PREWARM_MPS") == "1")
    def produce(publish, message):
        # Compute image features while the camera is being solved. Actual
        # association still uses the filtered field boxes and final mapping.
        pending = {}
        def emit(i, people):
            publish(i, [p for p in people if p.score >= .25])
            if shared is not None or prepare_samples:
                pending[i] = people
                if len(pending) == 8 or i == sample[-1]:
                    from .auto_identity import prepare_association
                    panels = bool(spec.track.jersey_numbers and os.getenv("HINDSIGHT_JERSEY_OCR"))
                    if isinstance(pixels, ScanPixels) and pixels.block is not None:
                        from .frame_workers import submit
                        lo, hi = sample.index(min(pending)), sample.index(i)
                        keys = sample[max(0,lo-1):hi+2]
                        pixels[keys[-1]]  # wait for the last neighbor
                        job = submit(pixels, "features", keys, dict(pending), fps, sample, panels)
                    else:
                        job = pool.submit(prepare_association, pixels, dict(pending), fps, sample=sample, panels=panels)
                    prep_jobs.append(job)
                    pending.clear()
        if shared is not None or len(pixels) == len(sample):
            return _detect(detector_spec, pixels, out_dir, force, message,
                           sample=sample, publish=emit)
        with VideoSource(detector_spec.video) as source:
            images = VideoFrames(source, ordered[0], ordered[-1]+1, max_bytes=1)
            return _detect(detector_spec, images, out_dir, force, message,
                           sample=sample, publish=emit)

    nearest = _nearest_boxes(ordered, {i:i for i in sample})
    with DetectionStream(produce, nearest, log) as stream:
        registration = _register(spec, frames, n_src, out_dir, force, log, boxes=stream)
        boxes, det_stage = stream.finish()
    return registration, boxes, det_stage, prep_jobs, stream.elapsed


def _render_frames(spec, frames, fps, n_src, out_dir, res, t0, force, log, pool=None):
    res.n_frames = len(frames)
    if not frames:
        res.problems.append("no frames decoded — check the window")
        return res
    ordered = sorted(frames)
    any_frame = frames[ordered[0]]
    size = (any_frame.shape[1], any_frame.shape[0])

    # Camera motion needs the nearest original detections, not a prediction.
    # Stream those masks on uncached automatic uploads, keeping the original
    # serial path for cached, pinned, assisted and in-memory jobs.
    fast = spec.track.identity_mode == "flow" and spec.track.full_roster_frame is None
    automatic_identity = fast or (spec.track.identity_mode == "sam2" and spec.track.full_roster_frame is None)
    checkpoint = time.perf_counter()
    def timed_stage(name):
        nonlocal checkpoint
        now = time.perf_counter()
        res.timings[name] = round(now - checkpoint, 3)
        checkpoint = now
    sample = _sample_frames(ordered, fps) if fast else None
    if sample:
        log(f"    detections: sampling {len(sample)} of {len(ordered)} source frames")
    overlap = (fast and isinstance(frames, VideoFrames) and spec.register.mode == "auto"
               and spec.register.propagate and len(sample) > 1
               and os.environ.get("HINDSIGHT_SERIAL_TRACKING") != "1"
               and ("detect" in force or not (out_dir/f"boxes-{spec.key('detect')}.json").exists()))
    prep_jobs = []
    shared = None
    scan = None
    if overlap:
        scan = scanned_pixels(spec.video, ordered[0], ordered[-1]+1)
        if pool and len(frames.cache) == len(frames) and (scan is not None or os.getenv("HINDSIGHT_CUDA") == "1"):
            shared = {i: frames.cache[i] for i in ordered}
            res.stages["decode"] = "shared"
        early = scan.work if scan is not None else None
        result = None
        if early is not None:
            if not force and not (out_dir/f"registration-{spec.key('register')}.json").exists():
                result = early.take(spec, fps, out_dir, log)
            if result is None:
                scan.finish_work()
        if result is None:
            result = _streamed(spec, frames, n_src, fps, out_dir, force, log, pool, shared)
            res.stages["scheduling"] = "streamed"
        else:
            res.stages["scheduling"] = "streamed-scan"
        registration, boxes, det_stage, prep_jobs, elapsed = result
        # Work already overlapped with the scan must not be added to wall time again.
        if res.stages["scheduling"] == "streamed-scan":
            res.timings["detectorWall"] = round(elapsed, 3)
            elapsed = max(0., elapsed - (checkpoint - early.started))
        res.timings["detection"] = round(elapsed, 3)
        checkpoint += elapsed
        if registration[-1] is not None:
            registration[-1].mask_boxes = _camera_masks(boxes, ordered, True)
    else:
        boxes, det_stage = _detect(spec, frames, out_dir, force, log, sample=sample)
        timed_stage("detection")
        registration = _register(spec, frames, n_src, out_dir, force, log, boxes=boxes)
    res.stages["detect"] = det_stage
    # Recorded here rather than only after the on-field cut, because the cut needs a
    # registration and a clip can fail to register. Reporting zero boxes for a clip
    # that detected five thousand of them points the next hour at the detector
    # instead of at the thing that actually broke.
    res.n_detected = sum(len(v) for v in boxes.values())
    res.n_boxes = res.n_detected

    base, field_spec, reg_stage, reg_problems, prop = registration
    from .registration.local import release
    if base is None or not automatic_identity or not spec.track.role_check:release()
    timed_stage("calibration")
    res.stages["register"] = reg_stage + ("+propagated" if prop is not None else "")
    res.problems.extend(reg_problems)
    if base is None:
        if fast:
            from .film_tracks import film_tracks
            film = film_tracks(frames, boxes, fps)
            from .scoreboard import read
            film["scoreboard"] = read(frames, fps, spec.snap_frame, log)
            atomic_json(out_dir / "film-tracks.json", film)
            if film["tracks"]:
                res.stages["film"] = "image"
            timed_stage("film")
        res.problems.append("no registration — nothing can be placed in yards")
        res.seconds = time.time() - t0
        return res

    src_reg = prop if prop is not None else _Static(base, field_spec, size)
    if prop is not None:
        prop.spec, prop.image_size = field_spec, size
    res.registration = src_reg
    paint_job = broadcast_job = None
    if overlap and pool:
        # Even when the complete movie exceeds RAM, the sparse checks can
        # overlap identity. Never pass the decoder or its LRU to a worker.
        # A single cache miss falls back to the complete original check.
        def snapshots_at(stride):
            keys = ordered[::stride]
            if all(i in frames.cache for i in keys):
                return {i: frames.cache[i] for i in keys}

        if prop is not None and not reg_stage.endswith("-end"):
            paint_images = snapshots_at(max(1, len(ordered)//10))
            if paint_images:
                paint_job = pool.submit(prop.paint_drift, paint_images, field_spec, every=1)
        if not spec.distance_yards:
            from .broadcast import infer_situation
            marker_images = snapshots_at(10)
            if marker_images:
                broadcast_job = pool.submit(infer_situation, marker_images, src_reg, sampled=True)

    # Low-confidence observations may support an existing athlete through
    # contact. They cannot establish field boundaries, snap or ball occlusions.
    def reliable(people):
        return [person for person in people if person.score >= .25] if fast else people

    projected = {}
    # The fast path uses the same ground anchor for sideline trimming,
    # on-field checks and snap motion. Project all boxes once and keep
    # the detector order while applying the distinct confidence masks.
    ground = {}
    for k, people in boxes.items():
        if fast:
            pts = (np.atleast_2d(src_reg.to_field(k,np.asarray([d.anchor()[0] for d in people]),0.))
                   if people else np.empty((0,2)))
            trusted = np.asarray([d.score >= .25 for d in people], dtype=bool)
            valid = np.isfinite(pts).all(axis=1)
            ground[k] = pts, trusted, valid
            if trusted.any():
                projected[k] = pts[trusted & valid]
            continue
        v = reliable(people)
        if not v:
            continue
        p = np.atleast_2d(src_reg.to_field(k, np.array([d.anchor()[0] for d in v]), 0.0))
        projected[k] = p[np.isfinite(p).all(axis=1)]
    if fast:
        # A pair of wide receivers can look like a bench crowd during a pan.
        # Only trim inside the painted boundary for a persistent crowd.
        cuts = broadcast_cuts(projected, field_spec, spec.detect.field_margin)
    else:
        cuts = sideline_cuts(projected, field_spec, spec.detect.field_margin)
    if spec.detect.sideline_cut:
        log(f"    sidelines: keeping field y {cuts[0]:.1f} to {cuts[1]:.1f} "
            f"(paint is 0 to {field_spec.width:.1f})")
    else:
        cuts = (-spec.detect.field_margin, field_spec.width + spec.detect.field_margin)
    if fast:
        margin = spec.detect.field_margin
        points = {}
        filtered = {}
        for k, (pts, trusted, valid) in ground.items():
            x,y = pts.T
            keep = (valid & (x >= -margin) & (x <= field_spec.length+margin)
                    & (y >= cuts[0]) & (y <= cuts[1]))
            filtered[k] = [d for d,ok in zip(boxes[k],keep) if ok]
            points[k] = pts[trusted & keep]
        boxes = filtered
        ground.clear()
    else:
        boxes = {k: _on_field(v, src_reg, k, field_spec, spec.detect.field_margin, cuts)
                 for k, v in boxes.items()}
    res.n_boxes = sum(len(v) for v in boxes.values())

    if spec.track.pre_teams and not fast:
        log("    uniforms: separating team colors")
        _label_kits(spec, frames, boxes, log)

    snap_estimate = None
    if automatic_identity and spec.snap_frame is None:
        from .automatic import field_points,snap_from_positions
        if fast:
            # The snap detector's filters are expressed in seconds. Map back to
            # the actual camera clock before any event, ball or video export.
            snap_estimate = snap_from_positions({i:points[f] for i,f in enumerate(sample)}, min(fps, 10))
            if snap_estimate.frame is not None:
                snap_estimate.frame = sample[snap_estimate.frame]
        else:
            points = field_points({k: reliable(v) for k,v in boxes.items()},src_reg)
            snap_estimate = snap_from_positions(points,fps)
        if snap_estimate.frame is not None:
            spec.snap_frame = snap_estimate.frame
            log(f"    automatic snap: source {spec.snap_frame} ({snap_estimate.confidence:.0%} confidence)")
        else:
            log(f"    automatic snap: unknown — {snap_estimate.reason}")

    # The scoreboard needs only the original snap window. Materialize the
    # selected references on the decoder thread so the worker never seeks
    # or evicts frames from the shared video cache during tracking.
    score_job = None
    if fast and pool and os.environ.get("HINDSIGHT_SERIAL_TRACKING") != "1":
        from .scoreboard import read, sample_indices
        snapshots = {i: frames[i] for i in sample_indices(frames, fps, spec.snap_frame)}
        if len(snapshots) > 1:
            score_job = pool.submit(read, snapshots, fps, spec.snap_frame, sampled=True)
            res.stages["scoreboard"] = "parallel"

    by_index = {i: boxes.get(f, []) for i, f in enumerate(ordered)}

    class _Seq:
        def detect(self, i, image=None):
            return [
                Detection(frame=i, x1=d.x1, y1=d.y1, x2=d.x2, y2=d.y2,
                          score=d.score, kind=d.kind, team=d.team)
                for d in by_index.get(i, [])
            ]

    cfg = PipelineConfig(
        fps=fps,
        snap_frame=spec.snap(n_src),
        spec=field_spec,
        image_size=size,
        gate_yards=spec.track.gate_yards,
        max_age=spec.track.max_age,
        min_hits=spec.track.min_hits,
        process_noise=spec.track.process_noise,
        measurement_noise=spec.track.measurement_noise,
        smooth_window=spec.track.smooth_window,
        keep_unlabelled=spec.track.keep_unlabelled,
        team_cost=spec.track.team_cost,
    )
    # Motion candidates require the fixed camera and masks, never a solved
    # identity. Process their pixels while the main thread follows players.
    flight = None
    if fast and spec.track.ball_motion and isinstance(frames, VideoFrames) and pool and os.environ.get("HINDSIGHT_SERIAL_TRACKING") != "1":
        masks = _camera_masks(boxes, ordered, True)
        if shared is not None and scan is not None and scan.block is not None:
            from .frame_workers import flight as measure_flight
            flight = pool.submit(measure_flight, scan, ordered, masks, src_reg, fps)
        else:
            flight = pool.submit(_flight, spec.video, ordered[0], ordered[-1]+1,
                                 masks, src_reg, fps,
                                 **({"pixels": shared} if shared is not None else {}))
        res.stages["flight"] = "parallel"
    timed_stage("formationMotion")
    if not automatic_identity:
        out = run_pipeline(_Seq(), _ByWindowIndex(src_reg, ordered), len(ordered), cfg)
    number_job = None
    fixed_roster = spec.track.full_roster_frame is not None or automatic_identity
    if automatic_identity:
        from .auto_identity import track as automatic_track
        try:
            kwargs = {}
            # OCR only consumes associated sample ticks, so it can overlap
            # even when memory limits prevent sharing the entire video.
            number_images = shared
            if (number_images is None and overlap and pool and spec.track.jersey_numbers
                    and all(k in frames.cache for k in sample)):
                number_images = dict(frames.cache)
            if number_images is not None and pool and spec.track.jersey_numbers:
                messages = []
                def submit_jerseys(reader, *args):
                    nonlocal number_job
                    def read_numbers():
                        start = time.perf_counter()
                        if scan is not None and scan.block is not None:
                            from .frame_workers import submit
                            data = args[-1] or {}
                            panels = {f: {"panels": row["panels"]} for f, row in data.items()
                                      if row.get("panels")}
                            from concurrent.futures.process import BrokenProcessPool
                            try:
                                result, feedback = submit(scan, "numbers", ordered,
                                                          *args[:-1], panels).result()
                                messages.extend(feedback)
                            except (BrokenProcessPool, OSError):
                                result = reader(*args, number_images, messages.append)
                        else:
                            result = reader(*args, number_images, messages.append)
                        return result, time.perf_counter()-start
                    number_job = pool.submit(read_numbers)
                kwargs["submit_jerseys"] = submit_jerseys
            if prep_jobs:
                prepared = {}
                from concurrent.futures.process import BrokenProcessPool
                for job in prep_jobs:
                    try:
                        prepared.update(job.result())
                    except (BrokenProcessPool, OSError):
                        # Missing features take the same live association path.
                        continue
                kwargs["prepared"] = prepared
                timed_stage("associationWait")
            tracked = automatic_track(frames,boxes,src_reg,fps=fps,fast=fast,
                snap=spec.snap_frame if spec.snap_frame is not None else ordered[0],
                weights=spec.track.identity_weights,cache_dir=out_dir/"identity-cache",
                capacity=spec.track.max_team_players,backward=spec.track.backward_check,
                snap_known=spec.snap_frame is not None,
                jerseys=spec.track.jersey_numbers,role_check=spec.track.role_check,
                detector_spec=spec.detect,role_model=spec.register.model if (spec.register.model or "").startswith("mlx:") else None,field_cuts=cuts,log=log,
                timings=res.timings, **kwargs)
        finally:release()
        count = len(tracked.roster)
        out = PipelineResult(tracked, res.n_boxes, len(ordered), len(ordered), count, count)
        if spec.snap_frame is None:
            for f in out.track.frames:
                f.events=[e for e in f.events if e!="ball_snap"]
        if snap_estimate:
            out.track.meta["snap_estimate"] = vars(snap_estimate)
    elif fixed_roster:
        from .identity import from_video
        out.track = from_video(frames, boxes, src_reg, spec.track.full_roster_frame,
                               fps, spec.snap_frame if spec.snap_frame is not None else ordered[0],
                               spec.track.max_team_players, spec.track.identity_anchors)
        log(f"    fixed identities: {len(out.track.roster)} anchored athletes; no new IDs after the formation")
    if spec.track.stitch and not fixed_roster:
        from .stitch import stitch as _stitch
        rep = _stitch(out.track, max_gap_s=spec.track.stitch_gap_s,
                      gate_yards=spec.track.stitch_gate)
        if rep.merged:
            log(f"    {rep.summary()}")
    if spec.track.drop_static_sideline and not fixed_roster:
        n = _drop_furniture(out.track, field_spec, spec.track.static_yards,
                            spec.track.sideline_band)
        if n:
            log(f"    dropped {n} tracks that never moved off a sideline")
    if automatic_identity:
        checkpoint = time.perf_counter()
    else:
        timed_stage("identity")
    res.track = out.track
    out.track.meta.setdefault("play_id", spec.name)
    if spec.bdb:
        out.track.meta["bdb"] = dict(spec.bdb)
    if fixed_roster:
        method = "automatic flow formation identities" if fast else "automatic SAM formation identities" if automatic_identity else "fixed formation identities"
        out.track.meta["teams"] = {"method": method, "max_players_per_team": spec.track.max_team_players}
    out.track.meta["clip"] = {
        "name": spec.name, "video": spec.video, "start_frame": spec.start,
        "stop_frame": spec.stop, "snap_source_frame": spec.snap_frame, "image_size": list(size),
        "registration_mode": spec.register.mode, "calibration_frame": spec.register.frame,
        "notes": spec.notes,
    }
    res.stages["track"] = "computed"
    log(f"    tracked: {len(out.track.roster)} players over {len(out.track.frames)} frames "
        f"({out.tracks_born} born, {out.tracks_kept} kept)")

    # t = 0 is the snap, so the frame a contract time names is snap + t * fps — not
    # window-start + t * fps. They coincide only when the snap is the first frame, which
    # is how an off-by-a-second clock hides.
    offset = spec.snap_frame if spec.snap_frame is not None else ordered[0]
    # verify and the renderer want plain rectangles; they are checking geometry and have
    # no business knowing what a Detection is.
    rects = {k: [(d.x1, d.y1, d.x2, d.y2) for d in v] for k, v in boxes.items()}
    timed = _ByTime(src_reg, fps, offset)

    if spec.track.teams and not fixed_roster:
        res.team_separation = _teams(spec, out.track, frames, rects, src_reg, fps, offset, log)

    res.report = verifymod.verify(out.track, timed, rects, fps=fps, frame_offset=offset)

    if spec.distance_yards:
        from .broadcast import check_markers
        res.markers = check_markers(frames, src_reg, spec.distance_yards)
        if res.markers.samples:
            log(f"    broadcast markers: {res.markers.measured:.2f} yd measured against "
                f"{spec.distance_yards:.0f} stated "
                f"({res.markers.error_yards:+.2f}, scatter {res.markers.straightness:.2f})")
            # The two lines are read here to check the registration's scale, and
            # they establish three more things nothing downstream can recover
            # without the video again: the yardline, the distance, and — since the
            # first-down line is always downfield — which way the offense is going.
            # A clip cut near the snap with no ball has no other automatic answer
            # to that last one, and every other inference depends on it.
            out.track.meta["broadcast"] = res.markers.situation()
            log(f"    situation: line of scrimmage x={res.markers.line_of_scrimmage:.1f}, "
                f"offense attacks {res.markers.attacks}")
    elif automatic_identity:
        from .broadcast import infer_situation
        situation=broadcast_job.result() if broadcast_job is not None else infer_situation(frames,src_reg)
        if situation:
            out.track.meta["broadcast"]=situation

    timed_stage("verification")
    if automatic_identity:
        from .scoreboard import read
        # Report only the wait which remains after identity and verification.
        out.track.meta["scoreboard"] = (score_job.result() if score_job is not None
                                        else read(frames, fps, spec.snap_frame, log))
        timed_stage("scoreboard")
    if spec.track.ball or spec.track.ball_motion or spec.track.carrier:
        try:
            masks = _camera_masks(boxes, ordered, fast) if fast else rects
            res.ball = _ball(spec, out.track, frames, src_reg, fps, offset, log, masks, flight)
        except Exception as e:  # noqa: BLE001 - a missing ball must not cost the video
            res.problems.append(f"ball tracking failed: {type(e).__name__}: {e}")
        if res.ball is not None:
            _merge_ball(out.track, res.ball, log)

    timed_stage("ballMotion")
    paint_audit = {}
    if prop is not None:
        if reg_stage.endswith("-end"):
            from .registration.end_view import alignment
            scores = {i: alignment(frames[i], prop.at(i)) for i in ordered[::max(1,len(ordered)//10)]}
        else:
            scores = paint_job.result() if paint_job is not None else prop.paint_drift(
                frames, field_spec, every=max(1, len(frames) // 10))
        paint_audit = {str(k): float(v) if np.isfinite(v) else None for k, v in scores.items()}
        failed = [k for k, v in scores.items() if np.isfinite(v) and v < spec.register.min_paint]
        if failed:
            res.problems.append(
                f"field paint alignment below {spec.register.min_paint:.2f}x on "
                f"{len(failed)}/{len(scores)} sampled frames; first at frame {failed[0]}"
            )
    timed_stage("fieldCheck")
    if automatic_identity and res.ball is not None:
        from .auto_pass import infer, apply, apply_snap
        hypothesis,reason = infer(out.track,res.ball.image_observations,src_reg,fps,offset)
        if (not hypothesis and not any(v is not None and v < spec.register.min_paint
                                      for v in paint_audit.values())
                and apply_snap(out.track, res.ball.image_observations, fps, offset)):
            reason = None
            log("    estimated snap transfer from visible flight")
        if hypothesis and _pass_during_drift(paint_audit, hypothesis, spec.register.min_paint):
            hypothesis = None
            reason = "field markings disagree with camera placement around the apparent pass"
            res.problems.append(reason)
        if hypothesis:
            accepted,reason=apply(out.track,hypothesis)
            if accepted:
                log(f"    automatic pass: throw {hypothesis['throwFrame']}, arrival {hypothesis['catchFrame']}, confidence {hypothesis['confidence']:.0%}")
        if reason:
            out.track.meta["automatic_pass_problem"]=reason
            log(f"    automatic pass: {reason}")

    if spec.reviewed_pass and not automatic_identity:
        from .video_play import apply_review
        apply_review(out.track, spec.reviewed_pass)
        log(f"    assisted ball ground path: {out.track.meta['ball']['by_source']}; throw/catch reviewed from film")

    timed_stage("ball")
    if number_job is not None:
        numbers, wall = number_job.result()
        for pid, entry in numbers.roster.items():
            out.track.roster[pid].num = entry.num
        out.track.meta["jerseys"] = numbers.meta["jerseys"]
        for message in messages:
            log(message)
        res.timings["jerseyWall"] = round(wall,3)
        timed_stage("jerseys")
    # Desktop playback reads tracking data directly. Browser and CLI movies
    # can take longer to encode than the actual analysis of a short play.
    deferred = fast and os.environ.get("HINDSIGHT_DESKTOP") == "1" and os.environ.get("HINDSIGHT_EAGER_MOVIES") != "1"
    if deferred:
        from .preview import recipe, revision
        plan = recipe(frames, src_reg, rects, fps, offset, spec.out_fps, field_spec)
        res.stages["render"] = "on-demand"
    else:
        res.video = verifymod.side_by_side(
            out_dir / "sidebyside.mp4", out.track, timed, frames, rects, field_spec,
            fps=fps, frame_offset=offset, out_fps=spec.out_fps,
            team_colors=TEAM_COLORS,
            ball_seen_at=(lambda t: (res.ball.at(t) or ballmod.BallSample(t, 0, 0, "none")).measured)
            if res.ball else None,
            ball_observations=res.ball.image_observations if res.ball else None,
        )
        if res.ball is not None and res.ball.image_observations:
            from .ball_motion import write_preview

            write_preview(out_dir / "ball-preview.mp4", frames, res.ball.image_observations,
                          src_reg, fps)
        res.stages["render"] = "computed"
    timed_stage("render")

    # Everything the render wants to complain about, written into the file rather
    # than only onto the console. devin_td registered with a fit the checks called
    # folded, collinear and "a hundred yards wrong and still perfect on its own
    # points" — and track.json came out carrying 41 players positioned in yards
    # with nothing in it to say the yards were fiction. A consumer reading the file
    # had no way to know, which is the whole failure mode this package is arranged
    # against.
    out.track.meta["render_problems"] = list(res.problems)
    out.track.meta["registration"] = registration_verdict(
        res.problems, res.stages.get("register"))
    if paint_audit:
        out.track.meta["registration"]["paint_alignment_samples"] = paint_audit
    out.track.meta["verification"] = {"agreement": res.report.agreement} if hasattr(res.report, "agreement") else {}
    atomic_json(out_dir / "track.json",out.track.to_json())
    if deferred:
        plan["revision"] = revision(out_dir)
        atomic_json(out_dir / "preview-plan.json", plan)
    else:
        (out_dir / "preview-plan.json").unlink(missing_ok=True)
    from . import bdb
    bdb.write_play(out_dir, out.track)
    report_txt = res.report.table()
    if res.markers is not None and res.markers.samples:
        report_txt += "\n\n" + res.markers.table()
    if spec.reviewed_pass:
        report_txt += "\n\nAssisted ball ground path (not detections): " + str(out.track.meta["ball"]["by_source"])
    if out.track.meta.get("automatic_pass"):
        report_txt += "\n\nAutomatic ball ground path (not detections): " + str(out.track.meta["ball"]["by_source"])
    (out_dir / "report.txt").write_text(report_txt + "\n")
    atomic_json(out_dir / "spec.json",spec.to_json(),indent=2)
    timed_stage("export")
    res.seconds = time.time() - t0
    return res


def _drop_furniture(track: PlayTrack, spec: fieldmod.FieldSpec,
                    static_yards: float, band: float) -> int:
    """Remove tracks that stand on a sideline and never move.

    Everyone on a bench is a person, is standing on a football field as far as the
    geometry is concerned, and is the wrong answer. This is the only property that
    actually distinguishes them from a player: the play happens and they do not move.
    """
    drop = []
    for pid in list(track.roster):
        pts = np.array([[f.players[pid].x, f.players[pid].y]
                        for f in track.frames if pid in f.players])
        if len(pts) < 2:
            continue
        moved = float(np.linalg.norm(pts.max(axis=0) - pts.min(axis=0)))
        near_edge = float(np.min([pts[:, 1].min(), spec.width - pts[:, 1].max()]))
        if moved <= static_yards and near_edge <= band:
            drop.append(pid)
    for pid in drop:
        track.roster.pop(pid, None)
        for f in track.frames:
            f.players.pop(pid, None)
    return len(drop)


def broadcast_cuts(projected, spec, margin):
    """Only infer a bench when people actually extend outside that sideline."""
    lo, hi = sideline_cuts(projected, spec, margin, min_crowd=4.)
    if not projected:
        return lo, hi
    outside = lambda test: sum(int(test(p[:,1]).sum()) for p in projected.values())/len(projected)
    if outside(lambda y: y < 0) < 2:
        lo = -margin
    if outside(lambda y: y > spec.width) < 2:
        hi = spec.width + margin
    return lo, hi


def sideline_cuts(pos_by_frame: dict[int, np.ndarray], spec: fieldmod.FieldSpec,
                  margin: float, min_crowd: float = 2.0) -> tuple[float, float]:
    """Where the field of play ends and the people watching it begin, read off the data.

    A margin around the sidelines does not remove a bench, and the reason is worth
    stating: a coach standing behind the far sideline has his feet hidden by the people
    in front of him, so the detector's box bottom lands on the chalk and the geometry
    places him *inside* the field, at y between 51 and 54 on this clip. No margin can
    exclude him without also excluding a receiver on the sideline, and his apparent size
    does not give him away either — at that depth a standing coach and a cornerback are
    within a few pixels of the same height.

    What gives him away is that he is not alone. Fifteen detections per frame pile into
    the two yards outside the numbers, a play puts one or two there, and between the two
    populations sits an empty band: on the reference clip, 0.03 detections per frame
    across y 48 to 50, against 0.7 just inside it and 4.8 just outside. That gap is the
    sideline as the pixels see it rather than as the paint claims it, and cutting at the
    emptiest bin removes fourteen bench detections a frame and keeps every player.

    The cut is only made where there is something to cut: a crowd beyond the line, at
    least ``min_crowd`` detections a frame. A clip filmed from a tripod with nobody on
    the touchline keeps the plain margin, because there the gap means nothing.
    """
    n = len(pos_by_frame) or 1
    ys = np.concatenate([p[:, 1] for p in pos_by_frame.values() if len(p)]) if pos_by_frame else np.zeros(0)
    if not len(ys):
        return (-margin, spec.width + margin)

    def cut(edge: float, outward: int) -> float:
        # Candidate lines from well inside the paint to a little beyond it. The crowd
        # does not politely stay outside the sideline — on this clip it straddles it,
        # because occluded feet put a standing coach two yards inside the chalk — so the
        # search has to start inside the field, not at its edge.
        cands = edge + outward * np.arange(-8.5, margin + 0.01, 1.0)
        best, best_density = None, np.inf
        for c in cands:
            lo, hi_ = min(c - 0.5, c + 0.5), max(c - 0.5, c + 0.5)
            density = float(((ys >= lo) & (ys < hi_)).sum()) / n
            beyond = float((ys >= c).sum() if outward > 0 else (ys <= c).sum()) / n
            if beyond < min_crowd:
                continue
            # Ties go to the line that keeps the most field: a cut is a cost, and the
            # emptiest band is usually several bins wide.
            if density < best_density - 1e-9 or (abs(density - best_density) <= 1e-9
                                                and best is not None
                                                and outward * c > outward * best):
                best, best_density = float(c), density
        return best if best is not None else edge + outward * margin

    return (cut(0.0, -1), cut(spec.width, +1))


def _on_field(dets, reg, frame, spec: fieldmod.FieldSpec, margin: float,
              cuts: tuple[float, float] | None = None):
    """Drop what is confidently a person and confidently not on the field.

    This is geometry, not confidence. A steward on the touchline and a fan in row three
    are both unmistakably people; both land outside the sidelines once the map is
    applied, and that is a far better filter than raising the detector's threshold until
    they go away and take the far-hash players with them.
    """
    if not dets:
        return []
    lo, hi = cuts if cuts is not None else (-margin, spec.width + margin)
    pts = np.array([d.anchor()[0] for d in dets], dtype=float)
    got = np.atleast_2d(reg.to_field(frame, pts, height_yards=0.0))
    keep = []
    for d, (x, y) in zip(dets, got):
        if np.isfinite(x) and np.isfinite(y) and -margin <= x <= spec.length + margin \
                and lo <= y <= hi:
            keep.append(d)
    return keep
