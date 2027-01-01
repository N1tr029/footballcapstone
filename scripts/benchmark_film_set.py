"""Exercise the packaged desktop upload pipeline on a pinned set of local films.

Run from the repository root with python -m scripts.benchmark_film_set APP NEW_DIR.
Only the original video goes to the app. Labels are for post-run scoring.
"""
import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
from statistics import mean

from .audit_tracking_visibility import audit
from .benchmark_desktop_upload import athlete_files, desktop_paths, file_hash, run
from .compare_tracking_runs import jobs


def load_manifest(path):
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("expected a nonempty list of films")
    ids, sources, groups = set(), set(), {}
    for case in cases:
        name, game, split = case["id"], case["game"], case["split"]
        if not all(re.fullmatch("[a-z0-9][a-z0-9_-]*", v) for v in (name, game, case["view"])):
            raise ValueError(f"invalid film, game or view ID for {name}")
        if split not in ("development", "holdout") or groups.setdefault(game, split) != split:
            raise ValueError(f"{game} must belong to a single split")
        if name in ids or case["sha256"] in sources:
            raise ValueError(f"duplicate recording or ID for {name}")
        if file_hash(Path(case["film"])) != case["sha256"] or not 0 < case["timeout"] < float("inf"):
            raise ValueError(f"source hash or timeout invalid for {name}")
        ids.add(name)
        sources.add(case["sha256"])
        if case.get("labels"):
            labels = Path(case["labels"])
            marks = json.loads(labels.read_text())
            if marks["sourceSha256"] != case["sha256"]:
                raise ValueError(f"labels do not match {name}")
            visibility(marks, [])  # Validate coordinates and person IDs before launching the app.
            case["labelSha256"] = file_hash(labels)
    return cases


def visibility(labels, tracks):
    # Missing frames, including entire missing plays, must retain their marks.
    boxes = {key: {} for key in labels["frames"]}
    seen, roster = set(), {}
    for track in tracks:
        clip = track["meta"]["clip"]
        relevant = {key for key in boxes if clip["start_frame"] <= int(key) < clip["stop_frame"]}
        if seen.intersection(relevant):
            raise ValueError("overlapping plays on a labeled frame")
        seen.update(relevant)
        prefix = clip["name"] + "/"
        roster.update({prefix + pid: info for pid, info in track["roster"].items()})
        for key in relevant:
            sample = track["meta"]["identity"]["sourceBoxes"].get(key, {})
            boxes[key] = {prefix + pid: rect for pid, rect in sample.items()}
    raw = {"meta": {"identity": {"sourceBoxes": boxes}}, "roster": roster}
    scores = audit(raw, {k: v for k, v in labels.items() if k != "clip"})["summary"]
    return {k: scores[k] for k in ("frames", "visible", "matched", "unmatchedTracks", "teamConflicts",
                                   "sameLinks", "changedLinks", "missingLinks", "trackOccupantChanges")}


def read_shot(folder, record, video):
    name = record["clip"]
    if not re.fullmatch(r"upload_" + re.escape(video) + r"_\d+", name):
        raise ValueError("unexpected clip in ledger")
    play = json.loads(record["result"] or "{}")
    stages = play.get("stages", {})
    shot = dict(ordinal=record["ordinal"], start=record["start"], stop=record["stop"],
                fps=round(record["fps"], 4), state=record["state"], analysisReady=False,
                stages=stages, seconds=play.get("stageSeconds", {}), problems=play.get("problems", []))
    raw = None
    if shot["state"] in ("ready", "film"):
        spec = json.loads((folder / "clips/specs" / (name + ".json")).read_text())
        reg, tracking = spec["register"], spec["track"]
        if (spec["name"] != name or play["clip"] != name or stages.get("detect") != "computed"
                or reg["mode"] != "auto" or reg.get("level") or reg.get("candidate_frames") or reg.get("homography")
                or reg.get("frame") is not None or spec.get("snap_frame") is not None
                or spec.get("reviewed_pass") or tracking.get("identity_anchors")
                or tracking.get("full_roster_frame") is not None):
            raise ValueError(f"expected fresh automatic analysis for {name}")
        output = folder / "runs" / name
        if shot["state"] == "ready":
            if not (play["hasTrack"] and stages["track"] == "computed" and stages["register"].startswith("computed")):
                raise ValueError(f"missing or reused replay for {name}")
            raw = json.loads((output / "track.json").read_text())
            clip = raw["meta"]["clip"]
            if (clip["name"], clip["start_frame"], clip["stop_frame"]) != (name, shot["start"], shot["stop"]) or (
                    not raw["frames"] or not raw["roster"] or raw["meta"]["identity"].get("operatorAnchors")):
                raise ValueError(f"stale or corrected replay for {name}")
            shot["analysisReady"] = bool(play["analysisReady"])
            # Keep checks along the camera path separate from the frame used
            # to establish field position. Null means insufficient visible paint.
            audit = raw["meta"].get("registration", {}).get("paint_alignment_samples", {})
            if audit:
                minimum = reg["min_paint"]
                weak = [int(f) for f, score in audit.items() if score is not None and score < minimum]
                missing = [int(f) for f, score in audit.items() if score is None]
                shot["fieldCheck"] = dict(minimum=minimum, anchor=clip["calibration_frame"],
                                          samples=len(audit), weakFrames=weak, unscoredFrames=missing,
                                          aligned=len(audit) - len(weak) - len(missing))
        elif play.get("hasTrack") or not json.loads((output / "film-tracks.json").read_text())["tracks"]:
            raise ValueError(f"missing film tracking for {name}")
    return shot, raw


def player_events(folder):
    log = folder / "viewer.log"
    events = log.read_text(errors="replace") if log.exists() else ""
    times = {k: int(ms) / 1000 for k, ms in re.findall(
        r"\[Upload timing\] (First frame|First available play|Replay ready|Split view) (\d+) ms", events)}
    opened = [(int(i), mode) for i, mode in re.findall(r"\[Upload timing\] Shot (\d+) (3D|film) ", events)
              if (folder / f"shot-{i}.jpg").is_file()]
    return times, opened, "[Upload timing] Checked all shots" in events


def inspect_upload(folder, case, issue=None, *, library=None, queue_jobs=None):
    times, opened, checked = player_events(folder)
    result = dict(id=case["id"], game=case["game"], view=case["view"], split=case["split"],
                  sha256=case["sha256"], timeout=case["timeout"], playerSeconds=times,
                  outcome="invalid", shots=[], playerVerified=False)
    tracks = []
    try:
        if library is None:
            library = folder
            uploads = jobs(folder)
        else:
            uploads = queue_jobs if queue_jobs is not None else jobs(library)
        if case["sha256"] not in uploads or (library == folder and len(uploads) != 1):
            raise ValueError("expected exactly one byte-identical upload")
        job = uploads[case["sha256"]]
        if job["attempt"] != 1:
            raise ValueError("unexpected retry")
        result["jobState"] = job["state"]
        result["lastStage"] = (job.get("progress") or {}).get("stage")
        result["scanSeconds"] = (job.get("result") or {}).get("scanSeconds")
        if job.get("finished") and job.get("started"):
            result["jobSeconds"] = round(job["finished"] - job["started"], 3)
        if job.get("error"):
            result["error"] = job["error"]
        ledger = (library / "runs/video-jobs.sqlite3").resolve()
        with closing(sqlite3.connect(ledger.as_uri() + "?mode=ro", uri=True)) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM play_jobs WHERE ticket=? ORDER BY ordinal", (job["id"],))
            pairs = [read_shot(library, row, job["videoId"]) for row in rows]
        shots = [s for s, _ in pairs]
        tracks = [t for _, t in pairs if t]
        result["shots"] = shots
        expected = [(s["ordinal"], "3D" if s["state"] == "ready" else "film") for s in shots]
        result["playerVerified"] = bool(checked and tracks and opened == expected and "Split view" in times)
        if issue == "timeout":
            outcome = "timeout"
        elif job["state"] == "failed" and "no playable field shot" in str(job["error"]):
            outcome = "no-field-shot"
        elif job["state"] != "done":
            outcome = "failed" if job["state"] == "failed" else "unfinished"
        elif not shots or len(shots) != len(job["result"]["plays"]):
            raise ValueError("incomplete shot ledger")
        elif tracks:
            outcome = "verified" if result["playerVerified"] else "unverified-replay"
        else:
            outcome = "film-only" if all(s["state"] == "film" for s in shots) else "failed"
        result["outcome"] = outcome
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError) as exc:
        result["error"] = str(exc)
        tracks = []
        if issue == "timeout":
            result["outcome"] = issue
    if case.get("labels"):
        path = Path(case["labels"])
        if file_hash(path) != case["labelSha256"]:
            raise ValueError("labels changed during benchmark")
        result["labelSha256"] = case["labelSha256"]
        result["visibility"] = visibility(json.loads(path.read_text()), tracks)
    return result


def summarize(rows):
    shots = [shot for row in rows for shot in row["shots"]]
    return {
        "recordings": len(rows),
        "gameGroups": len({r["game"] for r in rows}),
        "firstFrame": sum("First frame" in r["playerSeconds"] for r in rows),
        "withCandidates": sum(bool(r["shots"]) for r in rows),
        "verifiedSplit": sum(r["outcome"] == "verified" for r in rows),
        "candidates": len(shots),
        "replays": sum(s["state"] == "ready" for s in shots),
        "filmOnly": sum(s["state"] == "film" for s in shots),
        "analysisReady": sum(s["analysisReady"] for s in shots),
        "labeledRecordings": sum("visibility" in r for r in rows),
    }


def split_summary(rows):
    summary = summarize(rows)
    summary["outcomes"] = dict(Counter(r["outcome"] for r in rows))
    for key in ("game", "view"):
        summary[key] = {k: summarize([r for r in rows if r[key] == k])
                        for k in sorted({r[key] for r in rows})}
    # Give every game equal weight even when one has many cuts or many marks.
    groups = {}
    for row in rows:
        if "visibility" in row:
            groups.setdefault(row["game"], []).append(row["visibility"])
    scores = {}
    for game, labels in groups.items():
        totals = {key: sum(s[key] for s in labels) for key in labels[0]}
        links = sum(totals[k] for k in ("sameLinks", "changedLinks", "missingLinks"))
        scores[game] = {**totals,
                        "coverage": totals["matched"] / totals["visible"] if totals["visible"] else None,
                        "continuity": totals["sameLinks"] / links if links else None}
    summary["labeledGames"] = scores
    for key in ("coverage", "continuity"):
        values = [s[key] for s in scores.values() if s[key] is not None]
        summary[key + "GameMean"] = round(mean(values), 4) if values else None
    return summary


def build_hashes(app):
    player, data, backend = desktop_paths(app)
    windows = player.suffix.lower() == ".exe"
    root = player.parent if windows else app / "Contents"
    resources = backend.parent / "_internal/resources"
    files = (player if windows else root / "_CodeSignature/CodeResources",
             data / "Managed/Assembly-CSharp.dll", backend, resources / "data/models/yolo11s.pt",
             resources / "packages/tracking/models/carrier.joblib")
    reader = resources.parent / "jersey-ocr.exe"
    if windows and reader.is_file():
        files += (reader,)
    result = {path.relative_to(root).as_posix(): file_hash(path) for path in files}
    result.update({f"Athlete/{path.name}": file_hash(path) for path in athlete_files()})
    return result


def check_inputs(baseline, rows):
    previous = {r["id"]: r for r in baseline["recordings"]}
    if set(previous) != {r["id"] for r in rows}:
        raise ValueError("baseline and current recording sets differ")
    for row in rows:
        name = row["id"]
        old = previous[name]
        keys = ("sha256", "game", "view", "split", "timeout", "labelSha256")
        if any(row.get(k) != old.get(k) for k in keys):
            raise ValueError(f"benchmark inputs changed for {name}")
    return previous


def regressions(baseline, rows):
    """Flag losses per input so gains on another film can't offset them."""
    previous = check_inputs(baseline, rows)
    losses = []
    for row in rows:
        name = row["id"]
        old = previous[name]
        before, after = summarize([old]), summarize([row])
        for metric in ("firstFrame", "withCandidates", "verifiedSplit", "replays", "analysisReady"):
            if after[metric] < before[metric]:
                losses.append(f"{name} lost {metric}")
        if old["outcome"] != row["outcome"] and row["outcome"] in ("failed", "timeout", "unfinished", "invalid"):
            losses.append(f"{name} became {row['outcome']}")
        if before["replays"] + before["filmOnly"] > after["replays"] + after["filmOnly"]:
            losses.append(f"{name} lost tracked shots")
        if "visibility" in old:
            for metric in ("matched", "sameLinks", "unmatchedTracks", "teamConflicts", "trackOccupantChanges"):
                change = row["visibility"][metric] - old["visibility"][metric]
                direction = 1 if metric in ("matched", "sameLinks") else -1
                if change * direction < 0:
                    losses.append(f"{name} regressed on {metric}")
    return losses


def report(rows, hashes):
    return {"build": hashes, "recordings": rows,
            "splits": {name: split_summary([r for r in rows if r["split"] == name])
                       for name in ("development", "holdout")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/calibration/film-set.json"))
    parser.add_argument("--baseline", type=Path, help="Fail on lost playback or labeled accuracy per recording")
    args = parser.parse_args()
    cases = load_manifest(args.manifest)
    baseline = json.loads(args.baseline.read_text()) if args.baseline else None
    if baseline is not None:
        check_inputs(baseline, cases)
    app = args.app.resolve()
    hashes = build_hashes(app)
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", YOLO_OFFLINE="true")
    results = []
    for case in cases:
        folder = root / case["id"]
        issue = None
        print(f"Uploading {case['id']}", flush=True)
        try:
            run(app, Path(case["film"]).resolve(), folder, case["timeout"], verify_shots=True)
        except TimeoutError:
            issue = "timeout"
        except (RuntimeError, ValueError, OSError, sqlite3.Error) as exc:
            # The single-video benchmark raises on film-only and no-field jobs.
            # Score the original ledger, including all unfinished candidates.
            print(f"{case['id']} — {exc}", flush=True)
        result = inspect_upload(folder, case, issue)
        results.append(result)
        print(case["id"], result["outcome"], flush=True)
        (root / "recordings.json").write_text(json.dumps(results, indent=2) + "\n")
    if hashes != build_hashes(app):
        raise ValueError("desktop build changed during benchmark")
    summary = report(results, hashes)
    if baseline:
        summary["regressions"] = regressions(baseline, results)
    (root / "report.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary["splits"], indent=2))
    for loss in summary.get("regressions", []):
        print(loss)
    errors = {"invalid", "unfinished", "unverified-replay", "failed", "timeout"}
    if summary.get("regressions") or any(r["outcome"] in errors for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
