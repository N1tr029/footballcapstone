"""Compare two isolated, uncached automatic upload runs without rerunning inference.

Run python -m scripts.compare_tracking_runs BEFORE_DATA_DIR AFTER_DATA_DIR.
Read the service job ledger and artifacts locally. Match inputs by video bytes,
never by upload ID, filename, game, or the order in which jobs finished.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

if __package__:
    from .audit_tracking_visibility import audit
else:
    from audit_tracking_visibility import audit


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def jobs(folder):
    ledger = (folder / "runs/video-jobs.sqlite3").resolve()
    result = {}
    with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT video_id, document FROM jobs WHERE kind='analyze'")
        for vid, record in rows:
            if not re.fullmatch(r"[0-9a-f]{12}", vid or ""):
                raise ValueError("invalid upload ID")
            files = list((folder / "uploads").glob(vid + ".*"))
            if len(files) != 1:
                raise ValueError(f"{vid} needs exactly one matching video")
            fingerprint = digest(files[0])
            if fingerprint in result:
                raise ValueError(f"{vid} duplicates a source. Compare dedicated fresh runs.")
            result[fingerprint] = json.loads(record)
    if not result:
        raise ValueError(f"No upload jobs in {folder}")
    return result


def inspect_play(raw, labels=None):
    meta = raw["meta"]
    identity = meta["identity"]
    boxes = identity["sourceBoxes"]
    flight = meta.get("automatic_pass")
    # Exclude run IDs, paths and wall times. Keep every measured coordinate,
    # player assignment, ball and event, including non-annotated frames.
    parts = {"roster": raw["roster"], "frames": raw["frames"],
             "sourceBoxes": boxes, "pass": flight,
             "ballSightings": (meta.get("ball") or {}).get("image_observations", {}),
             "snap": meta["clip"].get("snap_source_frame")}
    hashes = {key: hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
              separators=(",", ":")).encode()).hexdigest() for key, value in parts.items()}
    result = {"outputHashes": hashes, "roster": len(raw["roster"]),
              "frames": len(raw["frames"]), "directBoxes": sum(map(len, boxes.values())),
              "snap": parts["snap"], "throw": flight and flight.get("throwFrame"),
              "arrival": flight and flight.get("catchFrame")}
    if labels is not None:
        # The input hash has already been matched. IDs change on each upload.
        marks = {k:v for k,v in labels.items() if k != "clip"}
        checked = audit(raw, marks)
        result["visibility"] = checked["summary"]
        result["identityReview"] = checked["occupantChanges"]
    return result


def inspect_job(folder, job, labels):
    if job["state"] != "done" or not (job.get("result") or {}).get("plays"):
        raise ValueError(f"unusable analysis job {job.get('id')} ({job['state']})")
    if job["attempt"] != 1:
        raise ValueError("retry cannot stand in for a fresh upload")
    plays = []
    reviewed = set()
    for entry in job["result"]["plays"]:
        name = entry["clip"]
        if not re.fullmatch(r"upload_" + re.escape(job["videoId"]) + r"_\d+", name):
            raise ValueError(f"unexpected clip for {job['videoId']}")
        stages = entry.get("stages", {})
        if not entry.get("hasTrack") or stages.get("track") != "computed" or stages.get("detect") != "computed" or not (
                stages.get("register", "").startswith("computed")):
            raise ValueError(f"{name} needs a fresh detection, registration and track")
        raw = json.loads((folder / "runs" / name / "track.json").read_text())
        if raw["meta"]["clip"]["name"] != name or not raw["frames"] or not raw["roster"]:
            raise ValueError(f"missing or stale output for {name}")
        clip = raw["meta"]["clip"]
        start, stop = clip["start_frame"], clip["stop_frame"]
        marks = None
        if labels:
            selected = {k:v for k,v in labels["frames"].items() if start <= int(k) < stop}
            if reviewed.intersection(selected):
                raise ValueError("overlapping clips contain the same reviewed frame")
            reviewed.update(selected)
            if selected:
                marks = {**labels, "frames": selected}
        row = inspect_play(raw, marks)
        row.update(window=[start,stop], stageSeconds=entry["stageSeconds"],
                   scheduling=stages.get("scheduling","serial"),
                   analysisReady=entry.get("analysisReady"), problems=entry.get("problems",[]))
        plays.append(row)
    if labels and reviewed != labels["frames"].keys():
        raise ValueError("some reviewed frames are missing")
    elapsed = job["finished"] - job["started"]
    if elapsed <= 0:
        raise ValueError("missing or invalid job duration")
    return {"seconds":round(elapsed,3), "scanSeconds":job["result"].get("scanSeconds"), "plays":plays}


def compare(before, after):
    changes = []
    if len(before["plays"]) != len(after["plays"]):
        changes.append("play count")
    for index, (old, new) in enumerate(zip(before["plays"],after["plays"]), 1):
        for key in ("window","analysisReady","problems","visibility","identityReview"):
            if old.get(key) != new.get(key):
                changes.append(f"play {index} {key}")
        for key,value in old["outputHashes"].items():
            if new["outputHashes"].get(key) != value:
                changes.append(f"play {index} {key}")
    return {"changePercent":round((after["seconds"]/before["seconds"]-1)*100,1),
            "changedOutputs":changes,"before":before,"after":after}


def report(before, after, label_dir):
    prior, current = jobs(before), jobs(after)
    if prior.keys() != current.keys():
        raise ValueError("input video hashes differ between runs")
    annotations = {}
    for path in sorted(label_dir.glob("*-fast-labels.json")):
        labels = json.loads(path.read_text())
        annotations[labels["sourceSha256"]] = (path.stem, labels)
    rows = []
    for sha in sorted(prior):
        name, marks = annotations.get(sha, (None, None))
        row = compare(inspect_job(before,prior[sha],marks),inspect_job(after,current[sha],marks))
        rows.append({"sourceSha256":sha,"annotations":name,**row})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--labels", type=Path, default=Path(__file__).resolve().parents[1]/"docs/calibration/visibility")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        results = report(args.before, args.after, args.labels)
    except (ValueError, KeyError, OSError, sqlite3.Error) as error:
        parser.error(str(error))
    serialized = json.dumps(results, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(serialized + "\n")
        for row in results:
            print(row["annotations"] or row["sourceSha256"][:12], row["before"]["seconds"],
                  "->", row["after"]["seconds"], "s", row["changePercent"], "%",
                  row["changedOutputs"] or "identical measured outputs")
    else:
        print(serialized)
    return int(any(r["changedOutputs"] for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
