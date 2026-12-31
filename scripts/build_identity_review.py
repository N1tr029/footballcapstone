"""Make an offline page for identity changes and missed players on labeled film."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from urllib.parse import quote

if __package__:
    from .audit_tracking_visibility import audit
    from .compare_tracking_runs import inspect_job, jobs
else:
    from audit_tracking_visibility import audit
    from compare_tracking_runs import inspect_job, jobs


def cases_for_play(raw, play, *, game, sha, source):
    """Expose only direct source boxes for the disputed track and its short loop."""
    fps = float(raw["meta"]["fps_in"])
    first, stop = play["window"]
    boxes = raw["meta"]["identity"]["sourceBoxes"]
    for change in play.get("identityReview", []):
        pid, start, end = change["track"], change["start"], change["end"]
        left = max(first, start - round(fps*.4))
        right = min(stop - 1, end + round(fps*.4))
        samples = {f:people[pid] for f,people in boxes.items()
                   if left <= int(f) <= right and pid in people}
        if str(start) not in samples or str(end) not in samples:
            raise ValueError("both endpoints require direct evidence")
        revision = play["outputHashes"]["sourceBoxes"]
        yield {**change, "key":f"{sha}/{revision}/{pid}/{start}-{end}",
               "sourceSha256":sha, "game":game, "src":source, "fps":fps,
               "left":left, "right":right, "boxes":samples}


def missed_players(raw, play, labels, detections, *, game, sha, source):
    """Keep one decision per missed torso, even when several share a frame."""
    first, stop = play["window"]
    marks = {f:v for f,v in labels["frames"].items() if first <= int(f) < stop}
    if not marks:
        return
    fps = float(raw["meta"]["fps_in"])
    revision = play["outputHashes"]["sourceBoxes"]
    # inspect_job has already verified source bytes and the clip window.
    check = audit(raw, dict(labels, frames=marks, clip=raw["meta"]["clip"]["name"]), detections)
    for row in check["frames"]:
        frame = row["frame"]
        for i, track in enumerate(row["trackByPoint"]):
            if track is not None:
                continue
            point = marks[str(frame)]["athletes"][i]
            x, y = point["x"], point["y"]
            if i in row["detectorOnly"]:
                reason = "Box found, no track"
            elif any(d.get("kind", "body") == "body" and d["x1"] <= x <= d["x2"]
                     and d["y1"] <= y <= d["y2"] for d in detections[str(frame)]):
                reason = "Shared box only"
            else:
                reason = "No box"
            yield dict(key=f"{sha}/{revision}/miss/{frame}/{i}/{x}-{y}",
                       sourceSha256=sha, game=game, src=source, fps=fps,
                       left=max(first, frame - round(.75*fps)),
                       right=min(stop-1, frame + round(.75*fps)),
                       start=frame, end=frame, point=point, reason=reason, boxes={})


def collect(root, label_dir, page, include_misses):
    sources = jobs(root)
    cases = []
    for path in sorted(label_dir.glob("*-fast-labels.json")):
        labels = json.loads(path.read_text())
        sha = labels["sourceSha256"]
        if sha not in sources:
            continue
        job = sources[sha]
        source = next((root/"uploads").glob(job["videoId"]+".*"))
        result = inspect_job(root, job, labels)
        for info, play in zip(job["result"]["plays"], result["plays"]):
            folder = root/"runs"/info["clip"]
            raw = json.loads((folder/"track.json").read_text())
            context = dict(game=labels.get("game",path.stem), sha=sha,
                           source=quote(Path(os.path.relpath(source, page.parent)).as_posix()))
            cases.extend(cases_for_play(raw, play, **context))
            if include_misses:
                caches = list(folder.glob("boxes-*.json"))
                if len(caches) != 1:
                    raise ValueError(f"Expected one detector cache for {folder}")
                cases.extend(missed_players(raw, play, labels, json.loads(caches[0].read_text()), **context))
    return cases


def build(root, label_dir, *, include_misses=False, also=(), output=None):
    page = output or root/("tracking-review.html" if include_misses else "identity-review.html")
    if page.suffix.lower() != ".html":
        raise ValueError("The output must be an HTML page")
    cases = []
    for folder in (root, *also):
        cases.extend(collect(folder, label_dir, page, include_misses))
    cases = list({case["key"]:case for case in cases}.values())
    if not cases:
        raise ValueError("No flagged changes on matching labeled uploads")
    template = Path(__file__).with_name("identity_review.html").read_text()
    payload = json.dumps(cases, allow_nan=False).replace("<", r"\u003c")
    page.write_text(template.replace("__REVIEW_CASES__",payload))
    return page, len(cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--also", type=Path, action="append", default=[], help="Include another local library")
    parser.add_argument("--misses", action="store_true", help="Include each unmatched human mark")
    parser.add_argument("--output", type=Path, help="Write a local .html page relative to the film folders")
    parser.add_argument("--labels", type=Path, default=Path(__file__).resolve().parents[1]/"docs/calibration/visibility")
    args = parser.parse_args()
    page, count = build(args.data_dir, args.labels, include_misses=args.misses, also=args.also, output=args.output)
    print(page, count, "intervals")
