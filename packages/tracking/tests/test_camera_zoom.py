"""Field-motion guards for zooms, close-ups, and weak paint."""
import cv2
import numpy as np

from gridiron_tracking.field import NCAA
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.registration.propagate import (
    PropagatedRegistration, _field_corners, _stripe_correction,
)


def test_trimmed_detector_preserves_full_frame_corners_and_empty_mask():
    rng = np.random.default_rng(9)
    gray = rng.integers(0, 256, (360, 640), dtype=np.uint8)
    mask = np.zeros_like(gray)
    assert _field_corners(gray, mask, 400) is None
    mask[126:288, 60:580] = 255
    mask[160:241, 220:340] = 0
    expected = cv2.goodFeaturesToTrack(gray, 400, .01, 8, mask=mask, blockSize=7)
    assert np.array_equal(_field_corners(gray, mask, 400), expected)


def test_painted_end_zone_supplies_real_scale_and_motion():
    texture = np.random.default_rng(22).integers(-28, 29, (320, 640, 1))
    frame = (np.array([46, 45, 160]) + texture).astype(np.uint8)
    motion = np.array([[1.025, 0., -6.], [0., 1.025, -3.]])
    current = cv2.warpAffine(frame, motion, (640, 320))
    reg = PropagatedRegistration(Homography(np.eye(3)))
    before, after = [cv2.cvtColor(x, cv2.COLOR_BGR2GRAY) for x in (frame, current)]
    hop, quality = reg._hop(before, after, 1, prev_image=frame)
    assert quality.ok and quality.reason == "turf similarity"
    assert np.allclose(hop[:2], motion, atol=.12)
    blank = np.zeros_like(after)
    assert reg._hop(before, blank, 2, prev_image=frame)[0] is None


def test_shadowed_stripes_correct_scale_with_no_pan():
    image = np.full((540, 960, 3), (52, 97, 55), np.uint8)
    # Preserve the image center. Only the downfield pitch is wrong.
    initial = Homography(np.array([[26., 0., 480-60*26], [0., -10., 535.], [0., 0., 1.]]))
    for x in range(45, 80, 5):
        u = 480 + 25*(x-60)
        cv2.line(image, (u, 0), (u, 535), (105, 125, 109), 3)
    update = _stripe_correction(image, initial, NCAA)
    assert update is not None
    fixed = Homography(initial.H @ update)
    assert np.allclose(fixed.to_image([[45, 30], [75, 30]]), [[105, 235], [855, 235]], atol=3.)


def test_perspective_guard_is_invariant_to_scale_and_accepts_optical_zoom():
    from gridiron_tracking.registration.propagate import _stable_perspective
    zoom = np.array([[1.08, -.02, -120.], [.02, 1.08, -30.], [0., 0., 1.]])
    assert _stable_perspective(zoom, 1920, 1080)
    assert _stable_perspective(-3 * zoom, 1920, 1080)
    # Many correspondences in a corner can support an invalid extrapolation.
    zoom[2, 0] = -.00048
    assert not _stable_perspective(zoom, 1920, 1080)
    assert not _stable_perspective(zoom * 5, 1920, 1080)
    assert not _stable_perspective(np.zeros((3, 3)), 1920, 1080)


def test_an_unstable_warp_triggers_an_independent_motion_check(monkeypatch):
    points = np.array([[[i % 8 * 10., i // 8 * 10.]] for i in range(40)], np.float32)
    support = np.ones((len(points), 1), dtype=np.uint8)
    unstable = np.eye(3)
    unstable[2, 1] = -.009
    monkeypatch.setattr(cv2, "goodFeaturesToTrack", lambda *a, **kw: points.copy())
    monkeypatch.setattr(cv2, "calcOpticalFlowPyrLK", lambda *a, **kw: (points, support, None))
    monkeypatch.setattr(cv2, "findHomography", lambda *a, **kw: (unstable, support))
    reg = PropagatedRegistration(Homography(np.eye(3)))
    gray = np.zeros((100, 160), np.uint8)
    step, reason = reg._hop(gray, gray, 1)
    assert step is None and reason.reason == "unstable perspective"
