"""Time both desktop detector precision modes on identical local images.

Run with PYTHONPATH=packages/tracking and the same app and manifest used by
scripts.benchmark_film_set. This microbenchmark excludes decode, startup and
camera tracking. The packaged runs measure those separately.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from .benchmark_film_set import file_hash, load_manifest


def power_state():
    def read(*args):
        return subprocess.check_output(["pmset", *args], text=True, timeout=5)
    mode = [line.split()[-1] for line in read("-g").splitlines() if "lowpowermode" in line]
    return {"source": read("-g", "batt").splitlines()[0], "lowPowerMode": mode == ["1"]}


def benchmark(app, manifest):
    from copy import copy
    import cv2
    import torch
    from ultralytics import YOLO
    from gridiron_tracking.detect.yolo import YoloDetector
    from gridiron_tracking.video import VideoSource

    if not torch.backends.mps.is_available():
        raise RuntimeError("The desktop MPS implementation requires Apple GPU acceleration")
    weights = app / "Contents/Resources/Backend/_internal/resources/data/models/yolo11s.pt"
    digest = file_hash(weights)
    cases = load_manifest(manifest)
    cv2.setNumThreads(2)
    fast = YoloDetector(str(weights), device="mps", imgsz=1280, conf=.05)
    if not fast.mps_half:
        raise RuntimeError("Expected the desktop detector")
    # A predictor may cast weights in place. Load a second copy from the
    # same file so FP32 never sees weights rounded by a previous FP16 pass.
    reference = copy(fast)
    reference.mps_half = False
    reference.model = YOLO(str(weights))
    rows = []
    for index, case in enumerate(cases):
        # Alternate the first mode across recordings. Warm both modes on
        # the same shape. Input selection is independent of the shot scanner.
        with VideoSource(case["film"]) as source:
            count = source.info.n_frames
            if count < 16:
                raise ValueError(f"expected at least 16 frames for {case['id']}")
            indices = [(2*i+1)*count//32 for i in range(16)]
            samples = [(f, source.frame(f)) for f in indices]
        if any(image is None for _, image in samples):
            raise RuntimeError(f"failed to decode {case['id']}")
        row = dict(id=case["id"], sha256=case["sha256"], frames=indices, power=power_state())
        for half in ([False, True] if index % 2 == 0 else [True, False]):
            detector = fast if half else reference
            detector.detect_batch(samples[:4])
            if detector.model.predictor.model.fp16 != half:
                raise RuntimeError("predictor did not switch precision")
            torch.mps.synchronize()
            start = time.perf_counter()
            results = []
            for offset in range(0, len(samples), 4):
                results.extend(detector.detect_batch(samples[offset:offset+4]))
            torch.mps.synchronize()
            duration = time.perf_counter() - start
            row["fp16" if half else "fp32"] = dict(seconds=round(duration, 6), boxes=sum(map(len, results)))
        if power_state() != row["power"]:
            raise RuntimeError("Power changed within a comparison pair")
        rows.append(row)
    return dict(weightsSha256=digest, device="mps", imgsz=1280, conf=.05, batch=4, recordings=rows,
                seconds={key:round(sum(r[key]["seconds"] for r in rows), 6) for key in ("fp32", "fp16")},
                frames=sum(len(r["frames"]) for r in rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--manifest", type=Path, default=Path("docs/calibration/film-set.json"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.environ.update(HINDSIGHT_DESKTOP="1", YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    report = benchmark(args.app, args.manifest)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(report["frames"], report["seconds"])
