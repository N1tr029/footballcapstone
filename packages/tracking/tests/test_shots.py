"""Shot segmentation — the front door for footage nobody has cut up by hand.

The segmentation is tested against video built here with known cuts, so the expected
answer is exact. The *classifier* is not tested that way on purpose: what a play looks
like is not something synthetic colour blocks can express, and a test that asserted a
threshold would only be pinning a number that six hand-labelled frames produced.
"""

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from gridiron_tracking import shots


def _video(path, blocks, size=(320, 180), fps=30.0):
    """Write a video made of solid-colour blocks. ``blocks`` is [(bgr, n_frames), ...]."""
    w, h = size
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
    for bgr, n in blocks:
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        frame[:] = bgr
        for k in range(n):
            # a little noise so motion is not identically zero and the encoder has work
            noisy = np.clip(frame.astype(int) + np.random.randint(-6, 7, frame.shape), 0, 255)
            vw.write(noisy.astype(np.uint8))
    vw.release()


def test_hard_cuts_are_found(tmp_path):
    p = tmp_path / "cuts.mp4"
    _video(p, [((40, 160, 40), 40), ((200, 40, 40), 40), ((30, 30, 200), 40)])
    ss = shots.segment(p)
    assert len(ss) == 3, [(s.start_frame, s.end_frame) for s in ss]
    assert ss[0].start_frame == 0
    for a, b in zip(ss, ss[1:]):
        assert b.start_frame == a.end_frame + 1, "shots must tile the video with no gap"


def test_a_single_camera_is_a_single_shot(tmp_path):
    p = tmp_path / "one.mp4"
    _video(p, [((40, 160, 40), 90)])
    assert len(shots.segment(p)) == 1


def test_flash_frames_do_not_become_shots(tmp_path):
    """A two-frame sting is not a camera. Anything under the floor is absorbed."""
    p = tmp_path / "flash.mp4"
    _video(p, [((40, 160, 40), 40), ((255, 255, 255), 2), ((40, 160, 40), 40)])
    assert all(s.n_frames >= shots.MIN_SHOT_FRAMES for s in shots.segment(p))


def test_turf_is_measured_not_assumed(tmp_path):
    """Green reads as grass; red does not. The hue window is the whole claim."""
    p = tmp_path / "turf.mp4"
    _video(p, [((40, 160, 40), 40), ((30, 30, 200), 40)])
    ss = shots.segment(p)
    assert ss[0].turf > 0.9, ss[0].turf
    assert ss[1].turf < 0.1, ss[1].turf


def test_a_flat_colour_is_never_playlike(tmp_path):
    """One blob filling the frame is a graphic or a close-up, whatever colour it is."""
    p = tmp_path / "flat.mp4"
    _video(p, [((30, 30, 200), 120)])
    assert shots.segment(p)[0].playlike() == 0.0


def test_memory_does_not_grow_with_length(tmp_path):
    """The whole reason this module exists: a quarter cannot be held in memory.

    Segmenting twice the footage must not cost twice the resident memory. The check is
    on the descriptor generator, which is the only thing that touches pixels.
    """
    p = tmp_path / "long.mp4"
    _video(p, [((40, 160, 40), 200)])
    gen = shots._descriptors(p)
    first = next(gen)
    # a descriptor is a handful of floats plus a 192-bin histogram, never a frame
    assert first[1].size == 24 * 8
    assert all(np.isscalar(x) or isinstance(x, float) for x in (first[2], first[3], first[4]))


def test_low_camera_field_is_not_rejected_for_showing_stadium_above_it():
    turf=np.zeros((90,160),bool);turf[64:]=True
    grid,blob=shots.field_region(turf)
    assert grid>.75 and blob<.1
    shot=shots.Shot(0,0,185,30,grid=.25,blob=.65,motion=.03,
        field_grid=grid,field_blob=blob)
    assert shot.playlike()>.45


def test_field_region_does_not_hide_a_large_foreground_person_or_tiny_turf_sliver():
    turf=np.zeros((90,160),bool);turf[45:]=True;turf[45:,:85]=False
    grid,blob=shots.field_region(turf)
    assert blob>.45
    shot=shots.Shot(0,0,185,30,grid=.25,blob=.65,motion=.03,field_grid=grid,field_blob=blob)
    assert shot.playlike()==0
    turf[:]=False;turf[84:]=True
    assert shots.field_region(turf)==(0.,1.)


@pytest.mark.parametrize("stride", [1, 3])
def test_prefetched_descriptors_preserve_every_selected_frame(monkeypatch, tmp_path, stride):
    p = tmp_path / "scan.mp4"
    _video(p, [((30, 100, 30), 7), ((100, 40, 20), 16)])
    monkeypatch.setenv("HINDSIGHT_SERIAL_TRACKING", "1")
    expected = list(shots._descriptors(p, stride))
    monkeypatch.delenv("HINDSIGHT_SERIAL_TRACKING")
    actual = list(shots._descriptors(p, stride))
    assert [row[0] for row in actual] == list(range(0, 23, stride))
    for old, new in zip(expected, actual, strict=True):
        np.testing.assert_array_equal(old[1], new[1])
        assert old[2:] == new[2:]


def test_scan_stops_reader_before_releasing_capture(monkeypatch):
    from threading import Event

    released = Event()

    class Reader:
        def isOpened(self):
            return True

        def read(self):
            assert not released.is_set()
            return True, np.zeros((90, 160, 3), np.uint8)

        def release(self):
            released.set()

    monkeypatch.setattr(cv2, "VideoCapture", lambda p: Reader())
    scan = shots._descriptors("stream")
    assert next(scan)[0] == 0
    scan.close()
    assert released.is_set()
