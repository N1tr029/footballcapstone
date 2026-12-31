"""Streaming decode keeps source pixels exact and memory independent of clip length."""
import numpy as np
import pytest

from gridiron_tracking.video import VideoFrames, VideoSource


def test_evicted_frames_are_redecoded_exactly_and_cache_stays_bounded(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "frames.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (128, 96))
    for i in range(20):
        writer.write(np.full((96, 128, 3), (i*8, 80, 120), np.uint8))
    writer.release()
    source = VideoSource(path)
    frames = VideoFrames(source, 0, 20, max_bytes=2*128*96*3)
    try:
        with VideoSource(path) as reference:
            for i in [*range(20), 0, 10, 2, 19]:
                assert np.array_equal(frames[i], reference.frame(i))
                assert frames.cached_bytes <= frames.max_bytes
                assert len(frames.cache) <= 2
        assert list(frames) == list(range(20))
        with pytest.raises(KeyError):
            frames[21]
    finally:
        frames.close()
    assert frames.cached_bytes == 0
    with pytest.raises(RuntimeError, match="closed"):
        frames[0]


def test_one_frame_larger_than_the_cache_is_not_retained():
    from types import SimpleNamespace
    closed = []
    source = SimpleNamespace(frame=lambda _: np.zeros((100, 100, 3), np.uint8), close=lambda: closed.append(True))
    frames = VideoFrames(source, 0, 1, max_bytes=100)
    assert frames[0].shape == (100, 100, 3)
    assert frames.cached_bytes == 0 and not frames.cache
    frames.close()
    assert closed


@pytest.mark.parametrize("readable", [0, 3])
def test_discovery_keeps_only_the_readable_prefix_even_when_container_overstates_length(readable):
    from types import SimpleNamespace
    source = SimpleNamespace(frame=lambda i: np.full((4, 4, 3), i, np.uint8) if i < readable else None,
                             close=lambda: None)
    frames = VideoFrames(source, 0, 100, max_bytes=48).discover_available()
    assert list(frames) == list(range(readable))
    assert len(frames) == readable and frames.cached_bytes <= 48
    for i in frames:
        assert np.all(frames[i] == i)
    with pytest.raises(KeyError):
        frames[readable]
    frames.close()


def test_invalid_cache_budget_does_not_open_the_video(monkeypatch):
    from gridiron_tracking import render
    from gridiron_tracking.clips import ClipSpec
    monkeypatch.setenv("FOOTBALL_FRAME_CACHE_MB", "invalid")
    monkeypatch.setattr(render, "VideoSource", lambda _: pytest.fail("opened before validating budget"))
    with pytest.raises(ValueError):
        render._decode(ClipSpec(name="invalid", video="unused.mp4"), lambda _: None)


def test_sparse_discovery_defers_color_conversion_and_stops_on_truncation():
    from types import SimpleNamespace

    reads = []
    def read(i):
        reads.append(i)
        return np.full((3, 3, 3), i, np.uint8) if i < 7 else None

    source = SimpleNamespace(frame=read, advance=lambda i: i < 7, close=lambda: None)
    frames = VideoFrames(source, 0, 100).discover_available(keep={1, 5, 10})
    assert 4 in frames and 7 not in frames and len(frames) == 7
    assert reads == [1, 5]
    assert np.all(frames[4] == 4) and reads == [1, 5, 4]
    frames.close()
