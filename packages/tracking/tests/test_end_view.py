"""Independent field geometry for the goal-facing camera fallback."""
import numpy as np
import pytest

from gridiron_tracking.field import NCAA
from gridiron_tracking.registration import end_view


def end_camera(try_mark=True, letters=True, mirror=False):
    import cv2

    img = np.full((540, 960, 3), (50, 110, 55), np.uint8)
    white = (235, 235, 235)
    for depth in [0, 5]:
        y = 140 + 40 * depth
        cv2.line(img, (0, y), (959, y), white, 4)
    for depth in [1, 2, 3, 4, 6, 7, 8, 9]:
        y = 140 + 40 * depth
        cv2.line(img, (606, y), (634, y), white, 4)
    if try_mark:
        cv2.line(img, (284, 260), (327, 260), white, 4)
    if letters:
        for x in range(70, 900, 125):
            cv2.rectangle(img, (x, 80), (x + 65, 100), white, -1)
    return cv2.flip(img, 1) if mirror else img


@pytest.mark.parametrize("mirror", [True, False])
def test_goal_geometry_uses_field_center_and_repeated_hashes(mirror):
    image = end_camera(mirror=mirror)
    result = end_view.calibrate({100+i: image for i in range(4)}, 30)
    assert result and result.frame == 100 and result.paint > 1.6
    assert result.evidence["confirmationFrame"] == 103
    x = 959-306 if mirror else 306
    sign = -1 if mirror else 1
    expected = [[110, NCAA.mid_y], [105, NCAA.mid_y-3*sign], [102, NCAA.mid_y]]
    actual = result.homography.to_field([[x, 140], [x+135*sign, 340], [x, 460]])
    np.testing.assert_allclose(actual, expected, atol=.15)


def test_goal_fails_closed_for_partial_or_conflicting_evidence():
    image = end_camera()
    assert end_view.solve(end_camera(try_mark=False)) is None
    assert end_view.solve(end_camera(letters=False)) is None
    assert end_view.calibrate({0: image}, 30) is None
    frames = dict.fromkeys(range(4), image)
    assert end_view.calibrate(frames, 30, level="nfl") is None
    frames[3] = end_camera(mirror=True)
    assert end_view.calibrate(frames, 30) is None
