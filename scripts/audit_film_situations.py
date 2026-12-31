"""Re-read saved desktop source windows locally, retaining every skipped decision.

Run python -m scripts.audit_film_situations PATH_TO_DESKTOP_BENCHMARK.
This reuses the original detector and camera output. It is not an upload timer.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path


def audit(folder):
    from gridiron_tracking.contract import PlayTrack
    from gridiron_tracking.scoreboard import read
    from gridiron_tracking.video import VideoFrames, VideoSource
    from gridiron_tracking.video_play import prepared

    rows = []
    records = json.loads((folder / "report.json").read_text())["recordings"]
    for recording in records:
        case = folder / recording["id"]
        if not recording["shots"]:
            continue
        video, = (case / "uploads").glob("*.*")
        digest = sha256()
        with video.open("rb") as f:
            for part in iter(lambda: f.read(1024*1024), b""):
                digest.update(part)
        if digest.hexdigest() != recording["sha256"]:
            raise ValueError(f"Recording changed in {case}")
        with VideoSource(video) as source:
            for shot in recording["shots"]:
                start, stop = shot["start"], shot["stop"]
                fps = source.info.fps
                row = dict(recording=recording["id"], shot=shot["ordinal"], state=shot["state"],
                           start=start, stop=stop)
                track = None
                snap = None
                if shot["state"] == "ready":
                    path, = (case / "runs").glob(f'*_{shot["ordinal"]:02}/track.json')
                    track = PlayTrack.from_json(json.loads(path.read_text()))
                    clip = track.meta["clip"]
                    if (clip["start_frame"],clip["stop_frame"]) != (start, stop):
                        raise ValueError(f"Source window mismatch for {path}")
                    clip["image_size"] = list(source.info.size)
                    snap = clip["snap_source_frame"]
                score = read(VideoFrames(source,start,stop),fps,snap)
                if track is None:
                    row.update(scoreboard=score,reason="No field-coordinate replay.")
                else:
                    track.meta["scoreboard"] = score
                    out, _ = prepared(track)
                    result = dict(out.meta["filmRead"])
                    result["markedFrames"] = len(result.pop("marks", []))
                    row.update(result)
                rows.append(row)
    projected = [r for r in rows if r["state"]=="ready"]
    def counts(group):
        scores = [r["scoreboard"] for r in group]
        return dict(shots=len(group), downDistance=sum(bool(s.get("down")) for s in scores),
                    clock=sum(bool(s.get("clock")) for s in scores),
                    margin=sum(bool(s.get("hasMargin")) for s in scores),
                    movement=sum(bool(r.get("kind")) for r in group),
                    combined=sum(bool(r.get("kind") and r["scoreboard"].get("down")) for r in group))
    return dict(method="Saved tracks with a new source scoreboard scan. Counts measure availability.",
                recordings=[dict(id=r["id"],sha256=r["sha256"],shots=len(r["shots"])) for r in records],
                allShots=counts(rows), fieldReplays=counts(projected), shots=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder",type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.folder),indent=2))
