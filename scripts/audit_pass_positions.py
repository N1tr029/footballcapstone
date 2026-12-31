"""Compare an automatic raw pass track with independently reviewed field points.

Use --offset for the original video frame corresponding to upload frame zero.
Role assignment comes exclusively from the automatic pass. A missed player or
pass stays in the denominator, even if the viewer draws an estimated position.
"""
import argparse
import json
import math
from pathlib import Path
import statistics


def audit(raw, review, offset=0):
    meta = raw["meta"]
    if meta["identity"].get("operatorAnchors"):
        raise ValueError("Do not score an operator-assisted track against its anchors")
    snap = meta["clip"].get("snap_source_frame")
    flight = meta.get("automatic_pass") or {}
    roles = {review["pass"][key]: key for key in ("passerId", "receiverId")}
    rows = []
    for point in review["identityAnchors"]:
        role = roles.get(point["playerId"])
        if role is None:
            continue
        frame = point["frame"] - offset
        row = dict(sourceFrame=frame, role=role, track=flight.get(role), yards=None)
        rows.append(row)
        if snap is None or not row["track"] or not raw["frames"]:
            continue
        t = (frame - snap) / meta["fps_in"]
        nearest = min(raw["frames"], key=lambda f: abs(f["t"] - t))
        if abs(nearest["t"] - t) > .5 / meta["rate"] + 1e-6:
            continue
        pos = nearest["players"].get(row["track"])
        if pos and pos.get("observed", True):
            row["yards"] = math.dist(point["field"], [pos["x"], pos["y"]])
    if not rows:
        raise ValueError("Review has no passer or receiver marks")
    errors = [r["yards"] for r in rows if r["yards"] is not None]
    summary = dict(reviewed=len(rows), available=len(errors),
                   withinOneYard=sum(x <= 1 for x in errors),
                   medianYards=round(statistics.median(errors), 3) if errors else None,
                   worstYards=round(max(errors), 3) if errors else None)
    return dict(summary=summary, points=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("track", type=Path)
    parser.add_argument("review", type=Path)
    parser.add_argument("--offset", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(audit(json.loads(args.track.read_text()), json.loads(args.review.read_text()),
                           args.offset), indent=2, allow_nan=False))
