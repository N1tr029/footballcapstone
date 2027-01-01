"""Local field registration and a scale-free fallback for single-shot uploads."""

import math
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
from fastapi import HTTPException
from scipy.optimize import linear_sum_assignment

from gridiron_tracking.contract import RATE
from gridiron_tracking.detect.yolo import YoloDetector
from gridiron_tracking.render import _decode, _detect
from gridiron_tracking.wide import suppress_nested

from .coverage import configure_full_field, summarize_image_coverage


def sample_long_clip(spec, width, height, count, max_frames, max_pixels):
    """Stream a snap-aligned, bounded sequence into request-private storage.

    Keep a whole-number frame map, especially for nonintegral rates such as
    29.97 fps. Never pad the end, duplicate a frame or seek through GOPs.
    """
    scale = min(1., 1280 / max(width, height), 720 / min(width, height))
    size = tuple(int(dim * scale / 2) * 2 for dim in (width, height))
    if min(size) < 2:
        raise HTTPException(422, "Export the clip with a standard video aspect ratio.")
    limit = min(max_frames, max_pixels // math.prod(size))
    if limit < 3:
        raise HTTPException(422, "Downscale this clip to fit the tracking window.")
    rate = RATE
    stride = spec.fps / rate
    stop = min(count, round(limit * stride))
    if spec.snap_frame >= stop:
        raise HTTPException(422, f"Choose a snap_frame between 0 and {stop - 1} or trim the clip.")
    snap = min(limit - 1, round(spec.snap_frame / stride))
    if round(spec.snap_frame - snap * stride) < 0:
        snap -= 1
    indices = [round(spec.snap_frame + (i - snap) * stride) for i in range(limit)]
    dest = Path(spec.video).with_name("samples.avi")
    # Lossless where available, with a portable OpenCV fallback. The pipeline
    # retains at most max_pixels during tracking and only one input frame here.
    for codec in ("FFV1", "MJPG"):
        writer = cv2.VideoWriter(str(dest), cv2.VideoWriter_fourcc(*codec), rate, size)
        if writer.isOpened():
            break
        writer.release()
    else:
        raise HTTPException(503, "OpenCV needs FFV1 or MJPEG support for longer clips.")
    cap = cv2.VideoCapture(spec.video)
    read = written = 0
    try:
        for i in range(stop):
            if not cap.grab():
                break
            read += 1
            if written == limit or indices[written] != i:
                continue
            ok, image = cap.retrieve()
            if not ok or image.shape[:2] != (height, width):
                raise HTTPException(422, "Export the clip with a single, constant resolution.")
            if size != (width, height):
                image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
            writer.write(image)
            written += 1
    finally:
        cap.release()
        writer.release()
    if snap >= written or written < 3:
        raise HTTPException(422, "The clip ended early. Check the selected snap and export a longer shot.")
    spec.video, spec.stop, spec.fps, spec.snap_frame = str(dest), written, rate, snap
    return size, indices[:written], read


def restore_timeline(data, indices, read, fps, snap):
    """Replace internal sample numbers only after matching and motion analysis."""
    quality, source = data["quality"], data["provenance"]
    if quality["decoded_frames"] != len(indices):
        raise HTTPException(422, "Unable to read the sampled clip. Re-export this shot at 720p.")
    rate, origin = source["fps"], source["snap_frame"]

    def timestamp(t):
        return round((indices[origin + round(t * rate)] - snap) / fps, 6)

    def restore_point(point):
        point["source_frame"] = indices[point["source_frame"]]
        point["t"] = round((point["source_frame"] - snap) / fps, 6)

    for frame in data["frames"]:
        restore_point(frame)
    for row in data["coverage"]["frames"]:
        restore_point(row)
    for metrics in data["movement"].values():
        for key in ("cut", "closest", "projection"):
            if metrics.get(key):
                restore_point(metrics[key])
        if metrics["peak_speed_t"] is not None:
            metrics["peak_speed_t"] = timestamp(metrics["peak_speed_t"])
    for event in data["interactions"]["engagements"]:
        for key in ("t_start", "t_end", "t_down", "t_first_contact"):
            if event.get(key) is not None:
                event[key] = timestamp(event[key])
        event["duration"] = round(event["t_end"] - event["t_start"], 6)
    if source["anchor_frame"] is not None:
        source["anchor_frame"] = indices[source["anchor_frame"]]
    source.update(fps=fps, snap_frame=snap)
    quality["decoded_frames"] = read


def _samples(spec, width, height):
    """Keep only three full-size views from the bounded analysis window."""
    cap = cv2.VideoCapture(spec.video)
    wanted = {0, spec.stop // 2, spec.stop - 1}
    samples = {}
    try:
        for i in range(spec.stop):
            if not cap.grab():
                break
            if i in wanted:
                ok, img = cap.retrieve()
                if not ok or img.shape[:2] != (height, width):
                    raise HTTPException(422, "Export the clip with a single, constant resolution.")
                samples[i] = img
    finally:
        cap.release()
    if not samples:
        raise HTTPException(422, "No readable video frames. Try exporting this shot as an H.264 MP4.")
    return samples


def _more_people(spec, samples):
    """Test whether overlapping crops earn their extra four passes per frame."""
    probe = spec.detect
    detector = YoloDetector(weights=probe.weights, backend=probe.backend, conf=probe.conf,
                            max_players=probe.max_players)
    frame = sorted(samples)[len(samples) // 2]
    image = samples[frame]
    base = detector.detect(frame, image)
    if base and np.median([d.height for d in base]) > .18 * image.shape[0]:
        return False
    wide = deepcopy(spec)
    configure_full_field(wide, tiled=True)
    for name in ("conf", "max_players", "tiles", "tile_overlap", "merge_iou"):
        setattr(detector, name, getattr(wide.detect, name))
    detector.trim_tile_edges = True
    extra = suppress_nested(detector.detect(frame, image))
    return len(extra) > len(base) and len(extra) >= len(base) * 1.08


def _estimate(samples, level):
    from gridiron_tracking.registration.auto_field import FieldNotFound, estimate_field

    try:
        return estimate_field(samples, level=level)
    except (FieldNotFound, cv2.error, np.linalg.LinAlgError):
        return None


def prepare_auto(spec, width, height, options):
    """Pin an independently solved view or explicitly request image coordinates."""
    samples = _samples(spec, width, height)
    if options.wide or (options.wide is None and width >= 640 and _more_people(spec, samples)):
        configure_full_field(spec, tiled=True)
    estimate = _estimate(samples, options.level)
    if estimate is None:
        return None
    matrix = np.asarray(estimate.matrix, dtype=float)
    if (estimate.frame not in samples or matrix.shape != (3, 3) or not np.isfinite(matrix).all()
            or np.linalg.matrix_rank(matrix) != 3 or not 0 <= estimate.rms_yards <= .75):
        return None
    spec.register.frame = estimate.frame
    spec.register.homography = matrix.tolist()
    spec.register.level = estimate.level
    return estimate


def _link(boxes, fps, width):
    """Assign detections once per image, using velocity and perspective-scaled gates."""
    tracks = []
    gap = max(1, min(6, round(.16 * fps)))
    for frame, detections in sorted(boxes.items()):
        if not detections:
            continue
        # Work in pixels. A close runner can move farther per frame than a
        # distant runner, so the gate scales with projected body height.
        seen = np.array([(*d.center, max(1, d.height), max(1, d.width)) for d in detections])
        active = [track for track in tracks if frame - track[-1][0] <= gap]
        matched = set()
        if active:
            prior = np.array([track[-1][1] for track in active])
            dt = np.array([frame - track[-1][0] for track in active])
            for i, track in enumerate(active):
                if len(track) > 1:
                    old_t, old = track[-min(4, len(track))]
                    velocity = (prior[i, :2] - old[:2]) / (track[-1][0] - old_t)
                    prior[i, :2] += velocity * dt[i]
            distance = np.linalg.norm(prior[:, None, :2] - seen[None, :, :2], axis=2)
            scale = (prior[:, None, 2] + seen[None, :, 2]) * .5
            change = np.abs(np.log(prior[:, None, 2:] / seen[None, :, 2:]))
            cost = distance / scale + .45 * change[:, :, 0] + .15 * change[:, :, 1]
            gate = (.38 + 4 * dt[:, None] / fps) * scale + width * .012
            cost[(distance > gate) | (change[:, :, 0] > .7)] = 1e6
            rows, cols = linear_sum_assignment(cost)
            for i, j in zip(rows, cols):
                if cost[i, j] < 1e6:
                    active[i].append((frame, seen[j]))
                    matched.add(j)
        for j, box in enumerate(seen):
            if j not in matched:
                tracks.append([(frame, box)])
    return [track for track in tracks if len(track) >= 3]


def _image_frames(boxes, fps, snap, width, height):
    rate = min(RATE, fps)
    grid = {}
    matched = {}
    for i in range(math.floor(max(boxes) * rate / fps + 1e-6) + 1):
        frame = round(i * fps / rate)
        grid[frame] = dict(t=round(i / rate - snap / fps, 4), source_frame=frame, players=[])
        matched[frame] = set()
    for number, track in enumerate(_link(boxes, fps, width)):
        pid = f"t{number}"
        hits = dict(track)
        times = sorted(hits)
        # Interpolate only between confirmed detections inside the short
        # association gate. Never extrapolate a player beyond the picture.
        u = [box[0] / width for _, box in track]
        v = [(box[1] + box[2] * .5) / height for _, box in track]
        indices = [i for i in grid if times[0] <= i <= times[-1]]
        for i, x, y in zip(indices, np.interp(indices, times, u), np.interp(indices, times, v)):
            if not 0 <= x <= 1 or not 0 <= y <= 1:
                continue
            if i in hits:
                matched[i].add(pid)
            grid[i]["players"].append(dict(id=pid, team="unknown", u=round(float(x), 6), v=round(float(y), 6)))
    return list(grid.values()), matched, rate


def image_analysis(spec, root, width, height, count, max_pixels, *, reason):
    """Provide stable screen anchors when the footage does not establish yards."""
    folder = spec.run_dir(root)
    # A failed registration may follow a successful detector pass. The cache
    # belongs to this request alone and is destroyed with the temporary clip.
    images = {}
    if not (folder / f"boxes-{spec.key('detect')}.json").exists():
        images, _, _ = _decode(spec, lambda _: None, max_pixels)
        if not images:
            raise HTTPException(422, "No readable frames in this video.")
    boxes, _ = _detect(spec, images, folder, set(), lambda _: None)
    if spec.track.full_field:
        boxes = {i: suppress_nested(dets) for i, dets in boxes.items()}
    if spec.snap_frame not in boxes:
        raise HTTPException(422, "The clip ended before the selected snap. Check the file and snap_frame.")
    frames, matched, rate = _image_frames(boxes, spec.fps, spec.snap_frame, width, height)
    ids = {p["id"] for frame in frames for p in frame["players"]}
    if not ids or sum(bool(frame["players"]) for frame in frames) < 2:
        raise HTTPException(422, "No stable player tracks. Use a longer, clearer shot or enable wide-field detection.")
    counts = {i: len(dets) for i, dets in boxes.items()}
    warnings = [reason, "Showing people in the image only. Mark four field landmarks to measure yards. "
                "Officials and people on the sidelines may be included. A person can receive a new "
                "track ID after an obstruction or a gap in detections."]
    if len(boxes) < count:
        warnings.append(f"Only the first {len(boxes)} video frames were analyzed. Trim or downscale the clip.")
    return {
        "mode": "image", "frames": frames, "movement": {}, "warnings": warnings,
        "coverage": summarize_image_coverage(frames, matched, counts),
        "quality": dict(agreement=None, tracks=len(ids), frames=len(frames), boxes=sum(counts.values()),
                        decoded_frames=len(boxes), camera_coverage=None, team_separation=0,
                        landmark_rms_yards=None),
        "provenance": dict(detector="OpenCV YOLOX-S", registration="unavailable", calibration="unavailable",
                           relative=False, level=spec.register.level, fps=spec.fps, output_fps=rate,
                           units="normalized_image", speed_units=None, time_origin="snap_frame",
                           snap_frame=spec.snap_frame, anchor_frame=None, ball_tracked=False,
                           positions="Bottom centers of detected people, normalized from the top left. "
                                     "Short gaps are interpolated only between detections.",
                           wide=spec.detect.tiles > 1, teams="unknown"),
        "interactions": dict(engagements=[], inferred=False, basis="No verified field scale."),
    }
