"""Short desktop recordings can share decoded pixels within one active job."""
import numpy as np
import pytest

from gridiron_tracking import video


def test_within_job_only(monkeypatch, tmp_path):
    source = tmp_path / "clip.mp4"
    other = tmp_path / "other.mp4"
    frame = np.zeros((4, 3, 3), np.uint8)
    monkeypatch.setattr(video, "_short_film_budget", lambda: 2 * frame.nbytes)
    with pytest.raises(RuntimeError, match="cancel"):
        with video.upload_decode():
            save = video._scan.get().begin(source, 3, 4, 2)
            save.append(frame)
            assert video.decoded_frames(source, [0])[0] is frame
            assert video.decoded_frames(source, [0, 1]) is None
            assert video.decoded_frames(source, [-1]) is None
            assert video.decoded_frames(other, [0]) is None
            with video.upload_decode():
                assert video.decoded_frames(source, [0]) is None
            assert video.decoded_frames(source, [0])[0] is frame
            raise RuntimeError("cancel")
    assert video.decoded_frames(source, [0]) is None


def test_over_budget_or_incorrect_header_discards_capture(tmp_path):
    frame = np.zeros((3, 4, 3), np.uint8)
    scan = video.ScanPixels(frame.nbytes)
    src = tmp_path / "clip.mp4"
    assert scan.begin(src, 4, 3, 2) is None
    assert scan.begin(src, 4, 3, 0) is None
    save = scan.begin(src, 4, 3, 1)
    save.append(frame)
    assert len(scan.frames) == 1
    save.append(frame)
    assert not scan.frames and scan.path is None
    save.append(frame)
    assert not scan.frames


def test_sparse_scan_keeps_source_indices_and_never_returns_partial_reads(monkeypatch, tmp_path):
    from gridiron_tracking.render import _sample_frames
    monkeypatch.setattr(video.sys, "platform", "darwin")
    monkeypatch.setenv("HINDSIGHT_SCAN_OVERLAP", "1")
    frame = np.zeros((10, 8, 3), np.uint8)
    monkeypatch.setattr(video, "_short_film_budget", lambda: 60 * frame.nbytes)
    source = tmp_path / "shot.mp4"
    with video.upload_decode(lambda path, count: None):
        scan = video._scan.get().begin(source, 8, 10, 90, 30)
        for i in range(90):
            scan.append(frame + i)
        scan.finish()
        assert scan.size <= scan.limit and len(scan.frames) == 90
        sample = _sample_frames(range(90), 30)
        pixels = video.decoded_frames(source, sample)
        assert all(np.all(pixels[i] == i) for i in sample)
        assert video.decoded_frames(source, [0, 1]) is None
        with pytest.raises(KeyError):
            scan[1]


def test_serial_and_non_desktop_never_reserve_full_video(monkeypatch):
    monkeypatch.delenv("HINDSIGHT_DESKTOP", raising=False)
    assert not video._short_film_budget()
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    monkeypatch.setenv("HINDSIGHT_SERIAL_TRACKING", "1")
    assert not video._short_film_budget()


def test_metal_shared_cache_respects_available_ram_and_explicit_limit(monkeypatch):
    from types import SimpleNamespace
    mb = 1024**2
    ram = SimpleNamespace(total=18*1024*mb, available=1500*mb)
    monkeypatch.setitem(video.sys.modules, "psutil", SimpleNamespace(virtual_memory=lambda: ram))
    monkeypatch.setattr(video.sys, "platform", "darwin")
    monkeypatch.setenv("HINDSIGHT_DESKTOP", "1")
    monkeypatch.delenv("HINDSIGHT_SERIAL_TRACKING", raising=False)
    monkeypatch.delenv("FOOTBALL_FRAME_CACHE_MB", raising=False)
    assert video._short_film_budget() == 0
    ram.available = 3200*mb
    assert video._short_film_budget() == 1664*mb
    ram.available = 8000*mb
    assert video._short_film_budget() == 2048*mb
    monkeypatch.setenv("FOOTBALL_FRAME_CACHE_MB", "300")
    assert video._short_film_budget() == 300*mb
