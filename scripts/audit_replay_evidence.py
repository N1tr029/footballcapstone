"""Separate available camera maps, player detections, and ball evidence.

Run python -m scripts.audit_replay_evidence PATH_TO_FRESH_BENCHMARK. All
measurements come from saved jobs. Counts describe available evidence,
not accuracy or the number of players who should have been visible.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from statistics import median

from .compare_tracking_runs import jobs
from .compare_film_windows import _camera_frames, compare_recording


def summarize_track(raw, plan):
    meta = raw["meta"]
    clip = meta["clip"]
    start, stop = clip["start_frame"], clip["stop_frame"]
    if (plan["start"], plan["stop"]) != (start, stop) or stop <= start:
        raise ValueError("replay and camera windows do not match")

    def checked(frame):
        frame = int(frame)
        if not start <= frame < stop:
            raise ValueError("evidence outside source window")
        return frame

    maps = {checked(k) for k, matrix in plan["maps"].items() if matrix is not None}
    identity = meta["identity"]
    if identity.get("operatorAnchors"):
        raise ValueError("automatic comparison cannot include manual identity anchors")
    boxes = {checked(k): v for k, v in identity.get("sourceBoxes", {}).items()}
    guides = identity.get("observationChecks", {}).get("contactPaths", [])
    offsets = {(checked(frame), path["playerId"]) for path in guides
               for frame, *_ in path["offsets"]}
    # Source boxes use the detector clock. Stored positions use the replay
    # clock. Do not count contact offsets or interpolated frames as detections.
    observations = [sum(p.get("observed", True) and not p.get("estimated", False)
                        for p in sample["players"].values()) for sample in raw["frames"]]
    ball = meta.get("ball") or {}
    pixels = {checked(k) for k, sighting in ball.get("image_observations", {}).items()
              if sighting.get("pixel") is not None}
    snap = (meta.get("snap_estimate") or {}).get("frame")
    return {
        "sourceFrames": stop - start, "mappedFrames": len(maps),
        "snapEstimate": checked(snap) if snap is not None else None,
        "detectorBoxesOnMappedFrames": sum(len(boxes.get(i, {})) for i in maps),
        "replaySamples": len(observations),
        "medianObservedPlayers": median(observations) if observations else None,
        "emptyReplaySamples": observations.count(0),
        "contactGuidePoints": len(offsets),
        "visibleBallFrames": len(pixels),
        "automaticPass": bool(meta.get("automatic_pass")),
    }


def coverage_gaps(original, current, mapped):
    """Attribute every missing original frame exactly once, even after a recut."""
    if original["sha256"] != current["sha256"]:
        raise ValueError("cannot compare different films")
    rate = compare_recording(original, current)["fps"]

    def frames(row, ready=False):
        return {i for shot in row["shots"] if not ready or shot["state"] == "ready"
                for i in range(shot["start"], shot["stop"])}

    goal = frames(original)
    candidates = frames(current)
    replays = frames(current, ready=True)
    if not mapped <= replays:
        raise ValueError("projection outside a current replay")
    return {"fps": rate, "originalFrames": len(goal), "mapped": len(goal & mapped),
            "outsideCurrentCuts": len(goal - candidates),
            "filmOnly": len(goal & (candidates - replays)),
            "withinPartialReplays": len(goal & (replays - mapped))}


def explain_gaps(root, reference, report):
    before = {row["id"]: row for row in reference["recordings"]}
    return {row["id"]: coverage_gaps(before[row["id"]], row, _camera_frames(row, root))
            for row in report["recordings"]}


def audit(root, report):
    result = {}
    for row in report["recordings"]:
        key = row["id"]
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", key) or key in result:
            raise ValueError("invalid or duplicate recording ID")
        folder = root / key
        saved = jobs(folder)
        if set(saved) != {row["sha256"]}:
            raise ValueError("source digest mismatch")
        job = saved[row["sha256"]]
        if job["attempt"] != 1:
            raise ValueError("expected a fresh upload")
        records = []
        for shot in row["shots"]:
            entry = dict(ordinal=shot["ordinal"], state=shot["state"],
                         analysisReady=shot["analysisReady"])
            records.append(entry)
            if shot["state"] != "ready":
                continue
            clip = f"upload_{job['videoId']}_{int(shot['ordinal']):02d}"
            if not re.fullmatch(r"upload_[0-9a-f]{12}_[0-9]+", clip):
                raise ValueError("invalid clip name")
            path = folder / "runs" / clip
            raw = json.loads((path / "track.json").read_text())
            plan = json.loads((path / "preview-plan.json").read_text())
            if (raw["meta"]["clip"]["name"] != clip or
                    (plan["start"], plan["stop"]) != (shot["start"], shot["stop"])):
                raise ValueError("replay does not match the benchmark")
            entry.update(summarize_track(raw, plan))
        result[key] = records
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("library", type=Path)
    parser.add_argument("--reference", type=Path, help="Break down missing frames from this film-set report")
    args = parser.parse_args()
    report = json.loads((args.library / "report.json").read_text())
    result = {"replays": audit(args.library, report)}
    if args.reference:
        result["gaps"] = explain_gaps(args.library, json.loads(args.reference.read_text()), report)
    print(json.dumps(result, indent=2))
