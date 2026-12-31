"""Make optional movies from a finished replay without repeating inference."""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import numpy as np

from .contract import PlayTrack
from .field import FieldSpec
from .registration.homography import Homography
from .video import VideoSource, VideoFrames


def recipe(frames, registration, rects, fps, offset, output_fps, field):
    maps = {}
    for frame in frames:
        h = registration.at(frame)
        if h is not None:
            maps[str(frame)] = h.H.tolist()
    return dict(start=min(frames), stop=max(frames)+1, maps=maps,
                field=asdict(field), boxes={str(k): v for k,v in rects.items()},
                fps=fps, offset=offset, outputFps=output_fps)


def revision(directory):
    # Bind the saved camera solve to the exact roster, ball, and clip window.
    return hashlib.sha256((directory / "track.json").read_bytes()).hexdigest()


def make(directory: Path, source: Path, target: Path, plan, ball_only=False):
    from .render import _ByTime, TEAM_COLORS
    from .verify import side_by_side
    from .ball_motion import write_preview

    data = (directory / "track.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != plan["revision"]:
        raise ValueError("Tracking changed during export")
    track = PlayTrack.from_json(json.loads(data))
    observations = {int(k):v for k,v in track.meta.get("ball",{}).get("image_observations",{}).items()}
    fps, offset = plan["fps"], plan["offset"]
    class Camera:
        spec = FieldSpec(**plan["field"])
        def at(self, frame):
            matrix = plan["maps"].get(str(frame))
            return Homography(np.asarray(matrix)) if matrix is not None else None
    camera = Camera()
    with VideoSource(source) as decoder:
        camera.image_size = decoder.info.size
        frames = VideoFrames(decoder, plan["start"], plan["stop"], max_bytes=32*1024*1024)
        if ball_only:
            if not observations:
                raise ValueError("No visible flight")
            write_preview(target, frames, observations, camera, fps)
        else:
            side_by_side(target, track, _ByTime(camera, fps, offset), frames,
                         {int(k):v for k,v in plan["boxes"].items()}, camera.spec,
                         fps=fps, frame_offset=offset, out_fps=plan["outputFps"],
                         team_colors=TEAM_COLORS, ball_observations=observations)
    if not target.exists() or target.stat().st_size == 0:
        raise OSError("Video encoder produced no movie")
