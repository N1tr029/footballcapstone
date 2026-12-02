"""Compare SAM precision/object batches on the same automatic formation and frames."""
import argparse
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/tracking"))
from gridiron_tracking.sam_video import track_boxes


def iou(a, b):
    overlap = max(0, min(a[2], b[2])-max(a[0], b[0])) * max(0, min(a[3], b[3])-max(a[1], b[1]))
    union = (a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - overlap
    return overlap / union if union else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("formation", type=Path)
    parser.add_argument("--weights", type=Path, default=Path("data/models/sam2.1_t.pt"))
    parser.add_argument("--output", type=Path, default=Path("runs/demo/sam-performance"))
    parser.add_argument("--frames", type=int, default=6)
    parser.add_argument("--configs", nargs="+", default=["32:1", "16:1", "16:2"])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    formation = json.loads(args.formation.read_text())
    cap = cv2.VideoCapture(str(args.video)); fps = cap.get(cv2.CAP_PROP_FPS)
    anchor = formation["frame"]; step = max(1, round(fps/10))
    cap.set(cv2.CAP_PROP_POS_FRAMES, anchor)
    frames = {}
    for frame in range(anchor, anchor+(args.frames-1)*step+1):
        ok, image = cap.read()
        if not ok: break
        frames[frame] = image
    cap.release()
    baseline = None; report = []
    for config in args.configs:
        precision, batch = map(int, config.split(":")); peak = 0
        def progress(done, count):
            nonlocal peak
            if torch.backends.mps.is_available():
                peak = max(peak, torch.mps.driver_allocated_memory())
            print(config, done, "/", count, flush=True)
        started = time.monotonic()
        row = {"precision": precision, "objectBatch": batch}
        try:
            boxes = track_boxes(frames, anchor, formation["boxes"], fps=fps, weights=args.weights,
                cache_dir=args.output/config.replace(":", "-"), precision=precision, object_batch_size=batch, progress=progress)
            row.update(seconds=round(time.monotonic()-started, 3), sampledFrames=len(boxes), peakDriverBytes=peak)
            (args.output/(config.replace(":", "-")+".boxes.json")).write_text(json.dumps(boxes))
            if baseline is None:
                baseline = boxes
            overlaps=[]; feet=[]; missing=0
            for frame, people in baseline.items():
                other = boxes.get(frame, {})
                missing += len(set(people).symmetric_difference(other))
                for player, box in people.items():
                    if player in other:
                        overlaps.append(iou(box, other[player]))
                        feet.append(float(np.linalg.norm(np.array([(box[0]+box[2])/2,box[3]])-
                            [(other[player][0]+other[player][2])/2,other[player][3]])))
            row.update(meanIoU=float(np.mean(overlaps)) if overlaps else None, minimumIoU=min(overlaps,default=None),
                       maximumFootShiftPixels=max(feet,default=None), changedMembershipSamples=missing)
        except Exception as error:
            row.update(error=f"{type(error).__name__}: {error}", seconds=round(time.monotonic()-started, 3))
        report.append(row)
        (args.output/"report.json").write_text(json.dumps(report,indent=2))
        print(json.dumps(row),flush=True)


if __name__ == "__main__": main()
