"""The concurrent path must preserve masks, failures and job cancellation."""
from threading import Event, get_ident

import pytest

from gridiron_tracking.detect import Detection
from gridiron_tracking.detection_stream import DetectionStream
from gridiron_tracking.render import _nearest_boxes


def test_camera_sees_exact_masks_while_detection_is_live():
    resume = Event()
    owner = get_ident()
    recorded = []
    samples = {5: [Detection(5, 1, 2, 3, 4)], 9: []}
    nearest = _nearest_boxes(range(5, 10), {i: i for i in samples})

    def detect(send, log):
        assert get_ident() != owner
        log("first")
        send(5, samples[5])
        assert resume.wait(3)
        send(9, [])
        return samples, "computed"

    def progress(message):
        assert get_ident() == owner
        recorded.append(message)

    with DetectionStream(detect, nearest, progress) as masks:
        assert masks.get(7) == [(1, 2, 3, 4)]  # Exact tie prefers the earlier frame.
        assert not masks.task.done()
        resume.set()
        assert masks.get(8) == []
        assert masks.get(5) == [(1, 2, 3, 4)]
        assert masks.get(100) is None
        assert masks.finish() == (samples, "computed")
        assert recorded == ["first"]


def test_detector_error_cannot_leave_registration_waiting():
    def broken(send, log):
        send(0, [])
        raise ValueError("could not read frame")

    with DetectionStream(broken, {0:0, 1:1}, print) as masks:
        assert masks.get(0) == []
        with pytest.raises(ValueError, match="could not read"):
            masks.get(1)
        with pytest.raises(ValueError, match="could not read"):
            masks.finish()


def test_missing_mask_and_empty_mask_have_different_meanings():
    with DetectionStream(lambda send, log: ({}, "computed"), {10:10}, print) as masks:
        with pytest.raises(RuntimeError, match="omitted sample"):
            masks.get(10)


def test_cancel_during_progress_joins_the_worker():
    class Canceled(BaseException):
        pass

    def stop(message):
        raise Canceled

    def detect(send, log):
        log("progress")
        assert stream.stopped.wait(3)
        send(0, [])

    # Bind the stream before __enter__ starts the producer thread.
    stream = DetectionStream(detect, {0:0}, stop)
    with pytest.raises(Canceled):
        with stream:
            stream.get(0)
    assert stream.task.done()
    assert isinstance(stream.task.exception(), InterruptedError)


def test_motion_and_paint_receive_identical_masks_in_different_orders():
    def detection(send, log):
        send(1, [Detection(1, 10, 20, 15, 40)])
        send(3, [])
        return {}, "computed"

    with DetectionStream(detection, {1:1, 2:1, 3:3, 4:4}, print) as stream:
        assert stream.get(3) == []
        assert stream.motion.get(1) == stream.get(2)
        assert stream.motion.get(3) == []
        with pytest.raises(RuntimeError, match="omitted sample 4"):
            stream.motion.get(4)


def test_detector_batch_preserves_empty_samples_and_rejects_short_batches():
    from gridiron_tracking.detect.yolo import YoloDetector
    from types import SimpleNamespace
    import numpy as np
    result = SimpleNamespace(boxes=None)
    detector = YoloDetector.__new__(YoloDetector)
    detector.tiles = 1
    detector.max_players = detector.registration = None
    detector.device = "cpu"
    detector.imgsz, detector.conf = 1280, .1
    samples = [(index, np.zeros((32,32,3), np.uint8)) for index in (9,12)]
    detector.model = SimpleNamespace(predict=lambda rows, **kwargs: [result]*len(rows))
    assert detector.detect_batch(samples) == [[], []]
    detector.model.predict = lambda rows, **kwargs: [result]
    with pytest.raises(RuntimeError, match="Incomplete"):
        detector.detect_batch(samples)


def test_paint_only_scan_declines_missing_evidence_without_model(tmp_path, monkeypatch):
    from gridiron_tracking.clips import ClipSpec
    from gridiron_tracking.registration import vision
    from gridiron_tracking.render import _anchor, _scan_frames

    spec = ClipSpec(name="closeup", video=str(tmp_path / "film.mp4"), start=0, stop=3)
    spec.register.mode = "auto"
    spec.register.scan_frames = 0
    frames = {0: None, 1: None, 2: None}
    assert _scan_frames(spec, frames, 3) == []
    monkeypatch.setattr(vision, "auto_register", lambda *a, **kw: pytest.fail("unexpected model call"))
    base, _, state, problems = _anchor(spec, frames, 3, tmp_path, set(), lambda *a: None, boxes={})
    assert base is None and state == "failed" and "deeper local search" in problems[0]


def test_failed_calibration_can_stop_the_motion_reader_without_stopping_detection():
    from gridiron_tracking.render import _FrameBag
    stop = Event()
    with DetectionStream(lambda send, log: ({0: [], 1: []}, "computed"), {}, print) as stream:
        images = _FrameBag({0: "first", 1: "second"}, stop).frames(0, 2)
        assert next(images) == (0, "first")
        stop.set()
        assert list(images) == []
        assert stream.finish() == ({0: [], 1: []}, "computed")


def test_desktop_precision_is_consistent_across_single_and_batch_inference(monkeypatch):
    from gridiron_tracking.detect.yolo import YoloDetector
    from gridiron_tracking.clips import ClipSpec
    from types import SimpleNamespace
    import sys

    seen = []

    def predict(images, **options):
        seen.append(options)
        return [SimpleNamespace(boxes=None)] * (len(images) if isinstance(images, list) else 1)

    model = SimpleNamespace(predict=predict)
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=lambda _: model))
    monkeypatch.setitem(sys.modules, "ultralytics.cfg", SimpleNamespace(DEFAULT_CFG_DICT={"quantize": None}))
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    spec = ClipSpec(name="precision", video="example.mp4")
    spec.detect.weights = "yolo11s.pt"
    spec.track.identity_mode = "flow"
    keys = [spec.key(stage) for stage in ("detect", "register", "track")]
    detector = YoloDetector("yolo11s.pt", device="mps")
    detector.detect(2, object())
    detector.detect_batch([(2, object()), (5, object())])
    assert all(r["quantize"] == 16 and r["imgsz"] == 1280 for r in seen)
    assert YoloDetector("yolo11s.pt", device="cpu")._precision() == {}
    assert YoloDetector("custom.pt", device="mps")._precision() == {}
    monkeypatch.delenv("HINDSIGHT_DESKTOP")
    assert YoloDetector("yolo11s.pt", device="mps")._precision() == {}
    assert all(spec.key(stage) != old for stage, old in zip(("detect", "register", "track"), keys))


def test_cuda_desktop_prewarm_and_precision_cache(monkeypatch, tmp_path):
    from gridiron_tracking.detect.yolo import YoloDetector, service_model
    from gridiron_tracking.clips import ClipSpec
    from types import SimpleNamespace
    import sys

    weights = tmp_path / "yolo11s.pt"
    weights.touch()
    calls = []
    def predict(images, **kwargs):
        calls.append(kwargs)
        return [SimpleNamespace(boxes=None)] * (len(images) if isinstance(images, list) else 1)

    net = SimpleNamespace(parameters=lambda: iter([SimpleNamespace(dtype="float16")]))
    predictor = SimpleNamespace(device="cuda:0", model=SimpleNamespace(model=net))
    yolo = lambda _: SimpleNamespace(predict=predict, predictor=predictor)
    cuda = SimpleNamespace(is_available=lambda: True, get_device_name=lambda: "GPU", synchronize=lambda: None)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(cuda=cuda))
    monkeypatch.setitem(sys.modules, "torchvision", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(YOLO=yolo))
    monkeypatch.setitem(sys.modules, "ultralytics.cfg", SimpleNamespace(DEFAULT_CFG_DICT={"half": False}))
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    monkeypatch.delenv("HINDSIGHT_CUDA", raising=False)
    spec = ClipSpec(name="cuda", video="example.mp4")
    spec.detect.weights = str(weights)
    spec.track.identity_mode = "flow"
    stages = ("detect", "register", "track", "verify")
    original = [spec.key(s) for s in stages]
    cold = service_model(weights)
    assert not calls
    monkeypatch.setenv("HINDSIGHT_CUDA", "1")
    warm = service_model(weights)
    detector = YoloDetector(weights)
    assert detector.model is warm and warm is not cold
    detector.detect(1, object())
    detector.detect_batch([(2, object()), (3, object())])
    assert len(calls) == 3 and all(c["half"] and c["device"] == "cuda" for c in calls)
    assert all(spec.key(s) != k for s, k in zip(stages, original))
    assert YoloDetector(weights, device="cpu").model is not warm
    assert YoloDetector("custom.pt", device="cuda")._precision() == {}
    cuda.is_available = lambda: False
    assert [spec.key(s) for s in stages] == original
    assert len(calls) == 3


def test_detector_mps_prewarm_reuses_blank_batch_predictor(tmp_path, monkeypatch):
    from gridiron_tracking.detect.yolo import service_model
    from types import SimpleNamespace
    import sys

    path = tmp_path / "yolo11s.pt"
    path.touch()
    calls = []
    def predict(images, **kw):
        assert len(images) == 4 and not any(image.any() for image in images)
        calls.append((kw["device"],kw["half"]))

    model = SimpleNamespace(parameters=lambda: iter([SimpleNamespace(dtype="float16")]))
    predictor = SimpleNamespace(device="mps", model=SimpleNamespace(model=model))
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True)),
        mps=SimpleNamespace(synchronize=lambda: calls.append("sync"))))
    monkeypatch.setitem(sys.modules, "torchvision", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "ultralytics.cfg", SimpleNamespace(DEFAULT_CFG_DICT={"half":False}))
    monkeypatch.setitem(sys.modules, "ultralytics", SimpleNamespace(
        YOLO=lambda _: SimpleNamespace(predict=predict, predictor=predictor)))
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    monkeypatch.setenv("HINDSIGHT_PREWARM_MPS", "1")
    monkeypatch.delenv("HINDSIGHT_CUDA", raising=False)
    assert service_model(path) is service_model(path, "mps")
    service_model(path, "cpu")
    assert calls == [("mps", True), "sync"]
