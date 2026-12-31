"""Score saved source-frame boxes against manually marked visible athletes.

Labels are JSON with sourceWidth, sourceHeight, and a frames object keyed by
zero-based source frame. Each frame contains athletes, a list of objects with
source-pixel x and y at the upper torso, optional team (in the track's kit
convention) and optional person (stable human-assigned token across frames).
Keep ambiguous edge fragments in a separate 'unclear' array. Mark the film
before looking at tracker outputs. Supply the matching boxes-*.json to also
measure the available detector coverage, including people outside the roster.

These metrics check point containment and sampled links. They cannot measure
distance in yards, continuous identity accuracy or visibility between samples.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linear_sum_assignment


def _assign(people, boxes):
    """Maximize distinct marked people covered, then prefer central torso hits."""
    if not people or not boxes:
        return {}
    ids = list(boxes)
    coords = np.asarray(list(boxes.values()), dtype=float)
    if coords.shape != (len(ids), 4) or not np.isfinite(coords).all():
        raise ValueError("expected finite x1,y1,x2,y2 source boxes")
    size = coords[:, 2:] - coords[:, :2]
    if np.any(size <= 0):
        raise ValueError("nonpositive box dimensions")
    points = np.asarray([[p["x"], p["y"]] for p in people])
    relative = (points[:, None, :] - coords[None, :, :2]) / size
    inside = ((relative >= 0) & (relative <= 1)).all(axis=2)
    # The maximum feasible cost per pair is <1. One invalid edge must
    # always cost more than the sum of every feasible edge in an assignment.
    distance = np.linalg.norm(relative - [.5, .35], axis=2)
    rows, cols = linear_sum_assignment(np.where(inside, distance, len(people) + 1))
    return {int(i): ids[j] for i, j in zip(rows, cols) if inside[i, j]}


def _ratio(n, d):
    return round(n / d, 4) if d else None


def audit(track, labels, detections=None):
    """Compare a saved raw track and optional detector cache without inference."""
    source = track["meta"]["identity"]["sourceBoxes"]
    roster = track["roster"]
    width, height = labels["sourceWidth"], labels["sourceHeight"]
    if not labels["frames"] or not (width > 0 and height > 0):
        raise ValueError("provide source dimensions and at least one labeled frame")
    if "clip" in labels and labels["clip"] != track["meta"]["clip"]["name"]:
        raise ValueError("labels and track refer to different clips")
    rows, links, previous = [], [], {}
    occupants, changes = {}, []
    for key, annotation in sorted(labels["frames"].items(), key=lambda item: int(item[0])):
        if int(key) < 0 or str(int(key)) != key:
            raise ValueError(f"expected a nonnegative source frame index, got {key}")
        if key not in source or (detections is not None and key not in detections):
            raise ValueError(f"source frame {key} was not sampled by all requested inputs")
        people = annotation["athletes"]
        names = [p["person"] for p in people if p.get("person")]
        if len(people) > 22 or len(names) != len(set(names)):
            raise ValueError(f"invalid athlete count or repeated person in frame {key}")
        for p in people:
            if not (0 <= p["x"] < width and 0 <= p["y"] < height):
                raise ValueError(f"point outside frame {key}")
        tracked = source[key]
        if not tracked.keys() <= roster.keys():
            raise ValueError(f"unknown track ID in frame {key}")
        matches = _assign(people, tracked)
        conflicts = []
        for i, person in enumerate(people):
            pid = matches.get(i)
            team = roster[pid].get("team") if pid else None
            if team and team != "unknown" and person.get("team") not in (None, "unknown", team):
                conflicts.append(pid)
            label = person.get("person")
            if not label:
                continue
            # Compare consecutive marks of this athlete. Breaking a link
            # through a miss prevents a later reacquisition hiding the gap.
            if label in previous:
                old_frame, old_id = previous[label]
                result = "same" if old_id == pid else "changed"
                if not old_id or not pid:
                    result = "missing"
                links.append(dict(person=label, start=old_frame, end=int(key),
                                  ids=[old_id, pid], result=result))
            previous[label] = int(key), pid
            # A missing player can hide an ID transfer if only same-person
            # links are counted. Also follow each track across labeled players.
            if pid:
                if pid in occupants:
                    start, last = occupants[pid]
                    if last != label:
                        changes.append(dict(track=pid, start=start, end=int(key), people=[last, label]))
                occupants[pid] = int(key), label
        row = dict(frame=int(key), visible=len(people), unclear=len(annotation.get("unclear", [])),
                   tracks=len(tracked), matched=len(matches), teamConflicts=conflicts,
                   trackByPoint=[matches.get(i) for i in range(len(people))],
                   unmatchedTracks=sorted(set(tracked) - set(matches.values())))
        if detections is not None:
            boxes = {j: [d["x1"], d["y1"], d["x2"], d["y2"]]
                     for j, d in enumerate(detections[key]) if d.get("kind", "body") == "body"}
            detected = _assign(people, boxes)
            row.update(detected=len(detected),
                       detectorOnly=sorted(detected.keys() - matches.keys()),
                       trackOnly=sorted(matches.keys() - detected.keys()))
        rows.append(row)

    def total(column):
        return sum(r[column] for r in rows)

    visible, matched = total("visible"), total("matched")
    slots = 22 * len(rows)
    same = sum(link["result"] == "same" for link in links)
    changed = sum(link["result"] == "changed" for link in links)
    summary = dict(frames=len(rows), roster=len(roster), fullRosterSlots=slots,
                   visible=visible, unclear=total("unclear"), visibleFraction=_ratio(visible, slots),
                   tracks=total("tracks"), matched=matched, matchedVisibleFraction=_ratio(matched, visible),
                   matchedFullRosterFraction=_ratio(matched, slots),
                   unmatchedTracks=total("tracks") - matched,
                   teamConflicts=sum(len(r["teamConflicts"]) for r in rows),
                   trackOccupantChanges=len(changes),
                   sameLinks=same, changedLinks=changed, missingLinks=len(links) - same - changed,
                   sameFractionOfAllLinks=_ratio(same, len(links)),
                   sameFractionOfPairedLinks=_ratio(same, same + changed))
    if detections is not None:
        summary.update(detected=total("detected"), detectedVisibleFraction=_ratio(total("detected"), visible),
                       detectorOnly=sum(len(r["detectorOnly"]) for r in rows),
                       trackOnly=sum(len(r["trackOnly"]) for r in rows))
    return dict(summary=summary, frames=rows, links=links, occupantChanges=changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track", type=Path, help="saved raw track.json with sourceBoxes")
    parser.add_argument("labels", type=Path, help="manually annotated visible athlete points")
    parser.add_argument("--detections", type=Path, help="matching boxes-*.json from this run")
    parser.add_argument("--source", type=Path, help="verify a fresh upload against the labels' sourceSha256")
    args = parser.parse_args()
    detections = json.loads(args.detections.read_text()) if args.detections else None
    track = json.loads(args.track.read_text())
    marks = json.loads(args.labels.read_text())
    if args.source:
        sha = hashlib.sha256()
        with args.source.open("rb") as video:
            for chunk in iter(lambda: video.read(1024*1024), b""):
                sha.update(chunk)
        if sha.hexdigest() != marks.get("sourceSha256"):
            parser.error("Source pixels must come from the labeled upload. File hash mismatch.")
        # Upload IDs differ across fresh runs even when the video is identical.
        marks.pop("clip", None)
    report = audit(track, marks, detections)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
