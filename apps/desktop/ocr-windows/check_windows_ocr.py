"""Offline contract check for a compiled Windows Hindsight OCR sidecar.

Run python check_windows_ocr.py path/to/jersey-ocr.exe. Requires OpenCV,
NumPy and a Windows OCR language pack. Every image is generated in memory.
"""
from __future__ import annotations

import argparse
import base64
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np


def image_request(image, scoreboard=False):
    ok, png = cv2.imencode(".png", image)
    assert ok
    return json.dumps({
        "png": base64.b64encode(png).decode("ascii"),
        "scoreboard": scoreboard,
    }).encode("ascii")


def scoreboard_request():
    strip = np.full((210, 1200, 3), 28, np.uint8)
    cv2.putText(strip, "HOME 27   04:26   AWAY 14", (30, 121),
                cv2.FONT_HERSHEY_SIMPLEX, 2.2, (250, 250, 250), 5, cv2.LINE_AA)
    return image_request(strip, scoreboard=True)


def jersey_request(number):
    panel = np.full((200, 242, 3), 255, np.uint8)
    cv2.putText(panel, str(number), (57, 135), cv2.FONT_HERSHEY_SIMPLEX,
                3.0, (0, 0, 0), 9, cv2.LINE_AA)
    return image_request(panel)


def check_box(entry):
    assert 0 < entry["confidence"] <= 1
    for start, length in (("x", "width"), ("y", "height")):
        assert 0 <= entry[start] < 1
        assert 0 < entry[length] and entry[start] + entry[length] <= 1.000001


def call(executable, data, *args):
    result = subprocess.run(
        [str(executable), *args], input=data, capture_output=True,
        check=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.stdout.splitlines()


def verify(executable):
    cv2.setNumThreads(1)
    cv2.ocl.setUseOpenCL(False)
    numbers = [12, 21, 24, 43, 67, 52, 80, 87]
    blank = image_request(np.full((160, 180, 3), 255, np.uint8))
    inputs = [blank, b"{}", scoreboard_request(),
              *[jersey_request(n) for n in numbers], blank]
    lines = call(executable, b"\n".join(inputs) + b"\n", "--stream")
    assert lines[0] == b"jersey-ocr-v1"
    assert len(lines) == len(inputs) + 1
    results = [json.loads(line) for line in lines[1:]]
    assert results[0] == results[1] == results[-1] == []
    for group in results:
        for entry in group:
            check_box(entry)
    for idx in (0, 2, 3):
        one_shot, = call(executable, inputs[idx])
        assert json.loads(one_shot) == results[idx]
    words = [e["text"] for e in sorted(results[2], key=lambda value: value["x"])]
    assert words == ["HOME", "27", "04:26", "AWAY", "14"], words
    hits = 0
    for expected, group in zip(numbers, results[3:-1]):
        assert len(group) <= 1
        if group:
            assert group[0]["number"] == expected, (expected, group)
            hits += 1
    # Check abstentions separately because WinRT versions differ.
    assert hits >= len(numbers) // 2, hits
    print(f"One-shot and stream agree. Five words and {hits}/{len(numbers)} numbers recognized.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    verify(parser.parse_args().executable.resolve(strict=True))
