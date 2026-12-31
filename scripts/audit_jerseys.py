"""Score confirmed jersey numbers at source-frame torso marks in a local film-set run."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from .audit_tracking_visibility import _assign


def score(tracks, labels):
    """Use each tracked box at most once. A missed player is still a missed number."""
    results = []
    for frame, marks in labels["frames"].items():
        matched = [t for t in tracks if frame in t["meta"]["identity"]["sourceBoxes"]]
        if len(matched) > 1:
            raise ValueError("Two clips cover the same labeled frame")
        meta = matched[0]["meta"] if matched else {}
        boxes = meta.get("identity", {}).get("sourceBoxes", {}).get(frame, {})
        accepted = meta.get("jerseys", {}).get("accepted", {})
        assignments = _assign(marks, boxes)
        for i, mark in enumerate(marks):
            expected = mark["number"]
            if expected is not None and (type(expected) is not int or not 0 <= expected <= 99):
                raise ValueError("Expected a football jersey number or null")
            pid = assignments.get(i)
            number = accepted.get(pid, {}).get("number")
            if expected is None:
                result = "unreadable"
            elif pid is None:
                result = "missing"
            elif number is None:
                result = "abstained"
            elif number == expected and matched[0]["roster"][pid]["team"] == mark["team"]:
                result = "correct"
            else:
                result = "wrong"
            results.append(dict(frame=int(frame), player=pid, expected=expected, confirmed=number, result=result))
    return results


def summarize(rows):
    counts = Counter(r["result"] for r in rows)
    readable = len(rows)-counts["unreadable"]
    return {**{k: counts[k] for k in ("correct", "wrong", "abstained", "missing", "unreadable")},
            "readable": readable, "recognition": counts["correct"]/readable if readable else None}


def run(root, cases):
    outputs = {}
    for name, labels in cases.items():
        folder = root/name
        sources = [p for p in (folder/"uploads").glob("*") if p.is_file()]
        if len(sources) != 1:
            raise ValueError(f"Expected one source recording for {name}")
        with sources[0].open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != labels["sourceSha256"]:
                raise ValueError(f"Source differs from jersey labels for {name}")
        tracks = [json.loads(p.read_text()) for p in sorted(folder.glob("runs/*/track.json"))]
        rows = score(tracks, labels)
        outputs[name] = dict(summary=summarize(rows), marks=rows)
    totals = summarize([r for output in outputs.values() for r in output["marks"]])
    return dict(summary=totals, recordings=outputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--labels", type=Path, default=Path("docs/calibration/visibility/jersey-sample.json"))
    args = parser.parse_args()
    print(json.dumps(run(args.root, json.loads(args.labels.read_text())), indent=2))
