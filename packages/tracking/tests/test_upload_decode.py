"""Regression checks for a bounded single-job scan and the marker detector."""
from contextlib import closing
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import pytest

from gridiron_tracking import video, broadcast


def test_decode_does_not_cross_upload_or_recording_boundaries(monkeypatch, tmp_path):
    monkeypatch.setattr(video, "_short_film_budget", lambda: 128)
    a = tmp_path / "a"
    b = tmp_path / "b"
    image = np.zeros((4,5,3),np.uint8)
    with video.upload_decode():
        scan = video._scan.get()
        save = scan.begin(a, 5, 4, 2)
        save.append(image)
        assert video.decoded_frames(a,[0])[0] is image
        assert video.decoded_frames(b,[0]) is None
        assert video.decoded_frames(a,[0,1]) is None
        with video.upload_decode():
            assert video.decoded_frames(a,[0]) is None
        assert video.decoded_frames(a,[0])[0] is image
    assert video.decoded_frames(a,[0]) is None


def test_truncation_wakes_reader_and_oversize_releases_frames(tmp_path):
    image = np.zeros((4,5,3),np.uint8)
    with closing(video.ScanPixels(120)) as scan, ThreadPoolExecutor(1) as pool:
        assert scan.begin(tmp_path, 5, 4, 3) is None
        save = scan.begin(tmp_path, 5, 4, 2)
        future = pool.submit(scan.__getitem__, 1)
        save.append(image)
        scan.finish()
        with pytest.raises(ValueError):
            future.result(timeout=2)
        save = scan.begin(tmp_path, 5, 4, 2)
        save.append(image)
        save.append(image)
        save.append(image)
        assert scan.path is None and not scan.frames


def test_published_frames_preserve_order(tmp_path):
    with closing(video.ScanPixels(60)) as scan, ThreadPoolExecutor(1) as pool:
        save = scan.begin(tmp_path, 5, 2, 2)
        a, b = np.zeros((2,5,3),np.uint8), np.ones((2,5,3),np.uint8)
        reader = pool.submit(lambda: [scan[i] for i in scan])
        save.append(a)
        save.append(b)
        scan.finish()
        first, last = reader.result(timeout=2)
        assert first is a and last is b


def test_packed_marker_rows_keep_source_coordinates():
    mask = np.zeros((300,200),np.uint8)
    mask[40:170,82:91] = 255
    mask[100:210,20:27] = 255
    rows = [5,57,73,90,110,140,175,250]
    np.testing.assert_array_equal(broadcast._stripe(mask, rows),
        broadcast._stripe(mask[rows], rows, packed=True))


def test_no_shared_state_when_disabled(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_SERIAL_TRACKING","1")
    with video.upload_decode():
        assert video._scan.get() is None
        assert video.scan_sink(Path("absent"),None) is None
        assert video.decoded_frames(Path("absent"), [7]) is None


def test_scan_result_requires_identical_window_camera_detector_and_clock(monkeypatch, tmp_path):
    from copy import deepcopy
    from gridiron_tracking import render
    from gridiron_tracking.clips import ClipSpec

    spec = ClipSpec(name="scan", video="demo.mp4", start=0, stop=50)
    spec.track.identity_mode = "flow"
    spec.register.mode = "auto"
    monkeypatch.setattr(render, "_streamed", lambda *a: "prepared")
    with closing(video.ScanPixels(150)) as source:
        source.begin(tmp_path, 1, 1, 50, fps=25)
        with closing(render._ScanWork(spec, source)) as work:
            take = lambda s, fps=25: work.take(s, fps, tmp_path, lambda _: None)
            assert take(spec) is None
            for i in range(50):
                source.append(np.zeros((1,1,3),np.uint8))
            source.finish()
            assert take(spec, 30) is None
            for target, field, value in (("", "start", 8), ("", "stop", 48),
                                         ("register", "frame", 5), ("detect", "conf", .79)):
                edited = deepcopy(spec)
                setattr(getattr(edited, target) if target else edited, field, value)
                assert take(edited) is None
            assert take(spec) == "prepared"


def test_chunk_boundary_keeps_previous_frame_for_cut_detection(monkeypatch, tmp_path):
    import cv2
    from gridiron_tracking import frame_workers, shots
    from multiprocessing.shared_memory import SharedMemory
    from types import SimpleNamespace

    frames = np.random.default_rng(23).integers(0, 256, (65, 90, 160, 3), np.uint8)
    frames[31:33] = 190
    data = iter(frames)
    camera = SimpleNamespace(read=lambda dest: (True, next(data)), grab=lambda: False)
    with ThreadPoolExecutor(2) as pool, closing(video.ScanPixels(frames.nbytes)) as scan:
        monkeypatch.setattr(frame_workers, "_pool", pool)
        scan.begin(tmp_path, 160, 90, len(frames))
        scan.block = SharedMemory(create=True, size=frames.nbytes)
        scan.buffer = np.ndarray(frames.shape, np.uint8, buffer=scan.block.buf)
        result = shots._parallel_scan(camera, scan)
        expected = list(shots._features(enumerate(frames), cv2))
        assert len(result) == len(expected)
        for actual, original in zip(result, expected):
            assert actual[0] == original[0] and actual[2:] == original[2:]
            np.testing.assert_array_equal(actual[1], original[1])


def test_worker_scan_is_identical_across_chunk_edges(monkeypatch, tmp_path):
    cv2 = pytest.importorskip("cv2")
    from multiprocessing.shared_memory import SharedMemory
    from gridiron_tracking import shots, frame_workers
    count = 68
    shape = (count, 120, 180, 3)
    frames = np.random.default_rng(99).integers(0, 256, shape, dtype=np.uint8)
    class Stream:
        i = 0
        def read(self, dest):
            dest[:] = frames[self.i]
            self.i += 1
            return True, dest
        def grab(self):
            return False
    with closing(video.ScanPixels(frames.nbytes)) as scan, ThreadPoolExecutor(2) as pool:
        monkeypatch.setattr(frame_workers, "_pool", pool)
        scan.begin(tmp_path, shape[2], shape[1], count, 30)
        scan.block = SharedMemory(create=True, size=frames.nbytes)
        scan.buffer = np.ndarray(shape, np.uint8, buffer=scan.block.buf)
        actual = shots._parallel_scan(Stream(), scan)
        expected = list(shots._features(((i,shots._thumbnail(a,cv2)) for i,a in enumerate(frames)),cv2))
        assert len(actual) == len(expected) == count
        for row, want in zip(actual, expected):
            for a, b in zip(row, want):
                np.testing.assert_array_equal(a, b)
    assert not scan.frames and scan.path is None


def test_unexpected_extra_frame_invalidates_partial_scan(tmp_path, monkeypatch):
    cv2 = pytest.importorskip("cv2")
    from gridiron_tracking import shots
    frames = np.zeros((4, 90, 160, 3), np.uint8)
    class Decoder:
        def isOpened(self):
            return True
        def read(self):
            if not self.remaining:
                return False, None
            return True, self.remaining.pop(0)
        def release(self):
            pass
        def __init__(self, path):
            self.remaining = list(frames)
    class Block:
        def close(self): pass
        def unlink(self): pass
    monkeypatch.setattr(cv2,"VideoCapture",Decoder)
    monkeypatch.setattr(video,"_short_film_budget",lambda:frames.nbytes)
    def invalid(_cap, pending):
        pending.append(frames[0])
        return None
    monkeypatch.setattr(shots,"_parallel_scan",invalid)
    with video.upload_decode():
        pending = video._scan.get()
        pending.begin(tmp_path,160,90,3,30)
        pending.block = Block()
        monkeypatch.setattr(video,"scan_sink",lambda *_:pending)
        assert len(list(shots._descriptors(tmp_path))) == 4
        assert video.decoded_frames(tmp_path,[0]) is None
