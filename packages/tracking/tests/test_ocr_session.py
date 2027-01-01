"""Exercise both native transports with a local helper, including Windows CRLF."""
import json
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import jerseys


pytestmark = pytest.mark.skipif(os.name != "posix", reason="Vision uses POSIX pipes")


@pytest.fixture
def helper(tmp_path, request, monkeypatch):
    selectable = getattr(request, "param", True)
    monkeypatch.setattr(jerseys._VisionSession, "selectable", selectable)
    if not selectable:
        monkeypatch.setenv("TEST_OCR_CRLF", "1")
    path = tmp_path / "fake-ocr"
    path.write_text(f"#!{sys.executable}\n" + r"""
import json, os, sys
from pathlib import Path
mode = os.getenv("TEST_OCR_MODE")
stream = "--stream" in sys.argv
with Path(__file__).with_suffix(".starts").open("a") as log:
    print("stream" if stream else "single", file=log)

def recognize(data):
    image = json.loads(data)["png"]
    print(json.dumps([{"number": 42, "confidence": .95, "length": len(image)}]), flush=True)

if stream and mode != "legacy":
    print("jersey-ocr-v1", end="\r\n" if os.getenv("TEST_OCR_CRLF") else "\n", flush=True)
    for line in sys.stdin:
        if mode == "crash":
            sys.exit(1)
        recognize(line)
else:
    data = sys.stdin.read()
    if data:
        recognize(data)
""")
    path.chmod(0o700)
    return path


@pytest.mark.parametrize("helper", [True, False], indirect=True)
def test_stream_handles_large_requests_and_reaps_worker_on_cancellation(helper):
    with pytest.raises(RuntimeError, match="cancelled"):
        with jerseys.native_session(helper) as session:
            assert session.worker is None
            for size in (7, 1024 * 1024, 5):
                payload = json.dumps({"png": "a"*size}).encode()
                assert json.loads(session.read(payload))[0]["length"] == size
            worker = session.worker
            raise RuntimeError("cancelled")
    assert worker.returncode == 0
    assert worker.stdin.closed and worker.stdout.closed
    assert helper.with_suffix(".starts").read_text().splitlines() == ["stream"]


@pytest.mark.parametrize("mode", ["legacy", "crash"])
@pytest.mark.parametrize("helper", [True, False], indirect=True)
def test_old_or_exited_helper_retries_current_crop_and_stops_probing(helper, monkeypatch, mode):
    monkeypatch.setenv("TEST_OCR_MODE", mode)
    with jerseys.native_session(helper) as session:
        for image in ("small", "larger"):
            data = json.dumps({"png": image}).encode()
            assert json.loads(session.read(data))[0]["length"] == len(image)
        assert session.worker is None
    assert helper.with_suffix(".starts").read_text().splitlines() == ["stream", "single", "single"]


@pytest.mark.parametrize("helper", [False], indirect=True)
def test_windows_pipe_supports_scoreboard_payloads(helper):
    pytest.importorskip("cv2")
    from gridiron_tracking.scoreboard import _captions
    with jerseys.native_session(helper) as session:
        for _ in range(2):
            assert _captions(np.zeros((223, 1800, 3), np.uint8), session, None)[0]["number"] == 42
    assert helper.with_suffix(".starts").read_text().splitlines() == ["stream"]


def test_jersey_consensus_uses_one_process_across_independent_frames(helper, monkeypatch, tmp_path):
    pytest.importorskip("cv2")
    monkeypatch.setattr(jerseys, "native_binary", lambda _: helper)
    frames = {i: np.full((100, 100, 3), i, np.uint8) for i in (0, 15, 30, 45)}
    boxes = {i: {"a": [10, 0, 80, 90]} for i in frames}
    track = SimpleNamespace(meta={}, roster={"a": SimpleNamespace(team="A")})
    accepted = jerseys.annotate(track, frames, boxes, fps=30, cache_dir=tmp_path)
    assert accepted["a"] == {"number": 42, "frames": 4, "confidence": 1}
    assert track.roster["a"].num == 42
    assert helper.with_suffix(".starts").read_text().splitlines() == ["stream"]


def test_number_panel_prefers_torso_and_preserves_contrast():
    cv2 = pytest.importorskip("cv2")
    for background, ink in [((18,18,18),(215,215,215)), ((235,235,235),(20,15,170)),
                            ((235,235,235),(135,45,12)), ((240,235,240),(24,24,24))]:
        crop = np.full((100,110,3),background,np.uint8)
        assert jerseys._number_panel(crop,200) is None
        cv2.putText(crop,"28",(34,68),cv2.FONT_HERSHEY_SIMPLEX,1.1,ink,4)
        quality, digits = jerseys._number_panel(crop,200)
        image = jerseys._panel_crop(digits)
        assert quality>12 and image.min()<20 and image[0].min()==255


@pytest.mark.parametrize("method", ["paint", "words"])
def test_field_calibration_shares_and_closes_one_worker_across_frames(helper, monkeypatch, tmp_path, method):
    pytest.importorskip("cv2")
    from gridiron_tracking.registration import paint_auto, word_calibration

    monkeypatch.setattr(jerseys, "native_binary", lambda _: helper)
    calls = []

    def landmarks(image, boxes, native):
        assert json.loads(native.read(b'{"png":"test"}'))[0]["number"] == 42
        calls.append(native.worker)
        return ([], [], []) if method == "paint" else []

    if method == "paint":
        calibrate = paint_auto.calibrate
        monkeypatch.setattr(paint_auto, "number_candidates", landmarks)
    else:
        calibrate = word_calibration.calibrate
        monkeypatch.setattr(word_calibration, "numbers", landmarks)
    frames = {i: np.zeros((10, 10, 3), np.uint8) for i in range(25)}
    assert calibrate(frames, {}, fps=30, cache_dir=tmp_path, level="nfl") is None
    assert len(calls) >= 2 and len(set(calls)) == 1
    assert calls[0].returncode == 0


def test_fixed_score_strip_is_excluded_only_on_moving_footage():
    rng = np.random.default_rng(14)
    clips = [(i, rng.integers(0, 255, (90,160,3), dtype=np.uint8)) for i in range(8)]
    for i, image in clips:
        image[73:78,30:130] = 33
    rows = jerseys._overlay_rows(clips)
    assert rows[73] and rows[77] and not rows[40]
    assert not jerseys._overlay_rows([clips[0]] * 8).any()
    assert not jerseys._overlay_rows(clips[:3]).any()


def test_nonfinite_confidence_cannot_confirm_a_jersey():
    assert jerseys.consensus([dict(number=41, frame=i, confidence=conf)
                              for i,conf in enumerate([1,1,float("nan"),float("inf"),1.2])]) is None


def test_turned_panel_corrects_a_shadowed_tilted_back():
    cv2 = pytest.importorskip("cv2")
    torso = np.full((100, 110, 3), 24, np.uint8)
    # A close pair can form one connected mark even with clear interiors.
    cv2.rectangle(torso, (33, 31), (72, 60), (190,190,190), -1)
    for x in (39, 58):
        cv2.rectangle(torso, (x, 36), (x+9, 55), (24,24,24), -1)
    torso[:, :54] //= 2
    matrix = cv2.getRotationMatrix2D((53,45), 24, 1)
    tilted = cv2.warpAffine(torso, matrix, (110,100))
    quality, channel = jerseys._turned_panel(tilted, 200)
    assert quality >= 14 and channel.shape[1] > channel.shape[0]
    image = jerseys._even_light(channel)
    assert image.shape == (200,242,3) and image[0].min() == 255
    assert image[50:150,62:121].min() < 40 and image[50:150,121:180].min() < 40
    assert jerseys._turned_panel(np.full_like(tilted, 110), 200) is None


def test_panel_prefetch_excludes_faint_boxes_and_matches_late_crop():
    from gridiron_tracking.detect import Detection
    cv2 = pytest.importorskip("cv2")
    image = np.full((320, 280, 3), 35, np.uint8)
    cv2.putText(image, "72", (53, 110), cv2.FONT_HERSHEY_SIMPLEX, 1.45, (192, 189, 190), 6)
    rect = (28., 30., 135., 240.)
    other = (40., 30., 160., 230.)
    bodies = {rect: Detection(0, *rect, score=.91), other: Detection(0, *other, score=.5)}
    prepared = jerseys.prepare_panels(image, bodies)
    assert set(prepared) == {rect}
    top, panel, turned = prepared[rect]
    expected = jerseys._panels(image, rect)
    assert top == expected[0] and (panel or turned)
    for actual, original in zip((panel,turned), expected[1:]):
        if original is None:
            assert actual is None
            continue
        assert original[0] == actual[0]
        assert not np.shares_memory(actual[1], image)
        np.testing.assert_array_equal(actual[1], original[1])


def test_in_between_crops_require_real_pixels_and_continuous_identity():
    frames = {f: np.full((180,200,3),f,np.uint8) for f in (0,1,2,3)}
    boxes = {0:{"a":[10,10,70,160]},3:{"a":[22,10,82,160]}}
    def nearby():
        return list(jerseys._nearby_torsos("a",{3},[0,3],boxes,frames,30))
    crops = nearby()
    assert [(f,int(body.min()),h) for f,body,h in crops] == [(1,1,150),(2,2,150)]
    del frames[1]
    assert [f for f,_,_ in nearby()] == [2]
    boxes[3]["a"] = [128,10,188,160]
    assert not nearby()
    boxes[3] = {"b":[22,10,82,160]}
    assert not nearby()


def test_leaning_back_rejects_plain_fabric_and_straight_stripes():
    pytest.importorskip("cv2")
    torso = np.full((90,100,3),225,np.uint8)
    assert jerseys._leaning_back(torso,175) is None
    torso[25:48,15:82] = (15,30,196)
    assert jerseys._leaning_back(torso,175) is None
