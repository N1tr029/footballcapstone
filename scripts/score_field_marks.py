"""Measure field error at annotated source pixels using saved desktop camera maps.

Use original image coordinates, with the origin at the top left. Each landmark
has a fixed field position in yards. Missing projections remain explicit. This
script only reads completed runs, so no annotation reaches the tracker.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from .compare_film_windows import camera_maps


def score_pixel(matrix, pixel, expected):
    if matrix is None:
        return None
    h = np.asarray(matrix, dtype=float)
    try:
        point = np.linalg.solve(h, [*pixel, 1.])
    except np.linalg.LinAlgError as exc:
        raise ValueError("singular field projection") from exc
    if not np.all(np.isfinite(point)) or abs(point[2]) <= 1e-10 * np.linalg.norm(point):
        raise ValueError("field projection at infinity")
    xy = point[:2] / point[2]
    error = np.linalg.norm(xy - expected)
    return dict(xy=np.round(xy, 3).tolist(), error=round(float(error), 3))


def score(marks, report, library):
    records = {r["id"]: r for r in report["recordings"]}
    results = []
    for case in marks["recordings"]:
        name = case["id"]
        if name not in records or records[name]["sha256"] != case["sha256"]:
            raise ValueError(f"field marks do not match {name}")
        frames = {sample["frame"] for mark in case["landmarks"] for sample in mark["samples"]}
        maps = {f: h for f, h in camera_maps(records[name], library) if f in frames}
        for mark in case["landmarks"]:
            expected = mark["expectedYards"]
            for sample in mark["samples"]:
                f = sample["frame"]
                measurement = score_pixel(maps.get(f), sample["pixel"], expected)
                results.append(dict(recording=name, landmark=mark["name"], frame=f,
                                    expectedYards=expected, measured=measurement))
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("marks", type=Path)
    parser.add_argument("library", type=Path, help="desktop benchmark directory containing report.json")
    args = parser.parse_args()
    print(json.dumps(score(json.loads(args.marks.read_text()),
                           json.loads((args.library / "report.json").read_text()), args.library), indent=2))
