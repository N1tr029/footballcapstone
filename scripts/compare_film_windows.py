"""Compare replay availability in the same source frames when the scanner changes.

Run python -m scripts.compare_film_windows BEFORE.json AFTER.json. An available
window says nothing about whether a particular athlete is visible or correctly
located. No predictions or interpolated tracks are used as ground truth.
"""
import argparse
import json
from pathlib import Path
import re

from .benchmark_film_set import check_inputs
from .compare_tracking_runs import jobs


def _windows(row):
    shots = sorted(row["shots"], key=lambda shot: shot["start"])
    end = 0
    for shot in shots:
        if not end <= shot["start"] < shot["stop"]:
            raise ValueError(f"overlapping or empty windows in {row['id']}")
        end = shot["stop"]
    return shots


def _total(shots):
    return sum(s["stop"] - s["start"] for s in shots)


def compare_recording(before, after):
    old, new = _windows(before), _windows(after)
    rates = {s["fps"] for s in old + new}
    if len(rates) > 1 or (rates and min(rates) <= 0):
        raise ValueError(f"inconsistent source clocks in {before['id']}")
    fps = next(iter(rates), None)
    ready = [s for s in new if s["state"] == "ready"]
    same_frames = {(s["start"], s["stop"]): s for s in new}
    eligibility_changes = []
    spans = []
    for shot in old:
        overlap = sum(max(0, min(s["stop"], shot["stop"]) - max(s["start"], shot["start"])) for s in ready)
        spans.append({"originalShot": shot["ordinal"], "frames": shot["stop"] - shot["start"],
                      "previousReplay": shot["state"] == "ready", "currentReplayFrames": overlap})
        # An unchanged net count can conceal losing a previously reviewable
        # play. Compare eligibility only on exact boundaries, never by ID or
        # partial overlap, since a different cut can include a different snap.
        other = same_frames.get((shot["start"], shot["stop"]))
        if other and "analysisReady" in shot and "analysisReady" in other:
            if shot["analysisReady"] != other["analysisReady"]:
                eligibility_changes.append(dict(originalShot=shot["ordinal"], currentShot=other["ordinal"],
                                                start=shot["start"], stop=shot["stop"],
                                                previous=shot["analysisReady"], current=other["analysisReady"]))
    original = _total(old)
    previous = _total([s for s in old if s["state"] == "ready"])
    current = sum(s["currentReplayFrames"] for s in spans)
    retained = sum(s["currentReplayFrames"] for s in spans if s["previousReplay"])
    return dict(id=before["id"], view=before["view"], game=before["game"], fps=fps,
                originalFrames=original, previousReplayFrames=previous, currentReplayFrames=current,
                retainedReplayFrames=retained, outsideOriginalFrames=_total(ready)-current,
                windows=spans, analysisChangesOnIdenticalWindows=eligibility_changes)


def totals(rows):
    spans = [s for row in rows for s in row["windows"]]

    def seconds(key):
        return round(sum(row[key]/row["fps"] for row in rows if row["fps"]), 3)

    return dict(originalWindows=len(spans), previousReplayWindows=sum(s["previousReplay"] for s in spans),
                nowComplete=sum(s["currentReplayFrames"] == s["frames"] for s in spans),
                nowPartial=sum(0 < s["currentReplayFrames"] < s["frames"] for s in spans),
                nowNone=sum(s["currentReplayFrames"] == 0 for s in spans),
                originalSeconds=seconds("originalFrames"), previousReplaySeconds=seconds("previousReplayFrames"),
                retainedReplaySeconds=seconds("retainedReplayFrames"), currentReplaySeconds=seconds("currentReplayFrames"),
                additionalReplaySecondsOutsideOriginal=seconds("outsideOriginalFrames"))


def camera_maps(row, root):
    """Yield source frame and projection for each verified replay window."""
    expected = {(s["start"], s["stop"]) for s in row["shots"] if s["state"] == "ready"}
    if not expected:
        return
    folder = root / row["id"]
    saved = jobs(folder)
    if set(saved) != {row["sha256"]}:
        raise ValueError("camera library does not match report")
    job = saved[row["sha256"]]
    for play in job["result"]["plays"]:
        if not play.get("hasTrack"):
            continue
        if not re.fullmatch(r"upload_" + re.escape(job["videoId"]) + r"_\d+", play["clip"]):
            raise ValueError("unexpected clip in camera library")
        plan = json.loads((folder / "runs" / play["clip"] / "preview-plan.json").read_text())
        start, stop = plan["start"], plan["stop"]
        if (start, stop) not in expected:
            raise ValueError("camera window does not match report")
        expected.remove((start, stop))
        for key, matrix in plan["maps"].items():
            if not start <= int(key) < stop:
                raise ValueError("camera map outside window")
            if matrix is not None:
                yield int(key), matrix
    if expected:
        raise ValueError("missing replay in camera library")


def _camera_frames(row, root):
    return {frame for frame, _ in camera_maps(row, root)}


def camera_seconds(before, after, roots):
    original = {i for s in before["shots"] for i in range(s["start"], s["stop"])}
    old = _camera_frames(before, roots[0])
    new = _camera_frames(after, roots[1])
    shots = before["shots"] or after["shots"]
    fps = shots[0]["fps"] if shots else 1
    return {name: round(len(indices)/fps, 4) for name, indices in (
        ("original", original), ("previous", old), ("retained", old & new),
        ("currentInOriginal", original & new), ("currentOutsideOriginal", new - original))}


def compare(before, after, camera_folders=None):
    previous = check_inputs(before, after["recordings"])
    result = {}
    for split in ("development", "holdout"):
        rows = [compare_recording(previous[r["id"]], r) for r in after["recordings"] if r["split"] == split]
        result[split] = {"views": {k: totals([r for r in rows if r["view"] == k])
                                    for k in sorted({r["view"] for r in rows})},
                         "recordings": rows}
        if camera_folders:
            current = {r["id"]: r for r in after["recordings"]}
            for row in rows:
                name = row["id"]
                row["cameraSeconds"] = camera_seconds(previous[name], current[name], camera_folders)
            for view, summary in result[split]["views"].items():
                values = [r["cameraSeconds"] for r in rows if r["view"] == view]
                summary["cameraSeconds"] = {k: round(sum(v[k] for v in values), 3) for k in values[0]}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--camera-folders", nargs=2, type=Path, metavar=("OLD", "NEW"),
                        help="Also intersect the actual camera maps saved by both desktop runs")
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.before.read_text()), json.loads(args.after.read_text()),
                             args.camera_folders), indent=2))
