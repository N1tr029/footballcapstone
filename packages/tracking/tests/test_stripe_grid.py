"""Geometry checks on generated turf, independent of the archived recordings."""
import numpy as np
import pytest

from gridiron_tracking.field import NCAA, NFL
from gridiron_tracking.registration import stripe_grid as grid
from gridiron_tracking.registration.homography import Homography

cv2 = pytest.importorskip("cv2")


def camera(center):
    # Side view from a camera 26 yards high, 35 yards behind the sideline.
    cosine, sine = np.cos(.4), np.sin(.4)
    lens = np.array([[1550., 0., 640.], [0., 1550., 360.], [0., 0., 1.]])
    return Homography(lens @ np.array([[1., 0., -center],
                                       [0., -sine, cosine*26 - sine*35],
                                       [0., cosine, cosine*35 + sine*26]]))


def scene(center=60, spec=NCAA, *, end_zone=True, hashes=True):
    h = camera(center)
    image = np.full((720, 1280, 3), (38, 112, 60), np.uint8)

    def stroke(x, start, stop, color):
        a, b = np.rint(h.to_image([[x, start], [x, stop]])).astype(int)
        cv2.line(image, a, b, color, 2)

    if end_zone:
        area = h.to_image([[0, 0], [10, 0], [10, 53.3], [0, 53.3]])
        cv2.fillConvexPoly(image, np.rint(area).astype(np.int32), (30, 35, 145))
    for x in range(10 if end_zone else 0, 111):
        if x % 5 == 0:
            stroke(x, 0, spec.width, (170, 180, 170))
        elif hashes:
            for edge, direction in zip(spec.hashes, (1, -1)):
                stroke(x, edge, edge + direction*2/3, (207, 212, 207))
    return h, image


def readings(h, positions, spec=NCAA, frames=(0, 6)):
    return [dict(number=50-abs(x-60), frame=f, row="far",
                 referencePixel=h.to_image([[x, spec.width-spec.number_inset-1]])[0].tolist())
            for f in frames for x in positions]


def test_faded_lines_and_ticks_survive_overlays_but_blank_grass_does_not():
    _, image = scene()
    image[image[:, :, 0] == 170] = (90, 139, 108)
    cv2.line(image, (500, 0), (430, 719), (0, 255, 255), 9)
    stripes, ticks = grid.grid(image)
    assert len(stripes) >= 5 and len(ticks) == 2
    assert grid.grid(image * 0) == ([], [])
    assert grid.grid(scene(hashes=False)[1])[1] == []


@pytest.mark.parametrize("spec", [NCAA, NFL])
def test_unseen_perspective_and_mirrored_numbers(monkeypatch, spec):
    from gridiron_tracking.registration import vision
    h, image = scene(spec=spec)
    stripes, ticks = grid.grid(image)
    # No spectators or jerseys in this fixture. The shifted control for
    # paint_alignment sees no white on a perfectly empty field.
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    marks = readings(h, [50, 70], spec)
    solution = grid._place(image, stripes, ticks, marks, None)
    assert solution and solution.spec == spec
    test = [[47, 12], [62, 39], [71, 18]]
    assert np.max(abs(solution.homography.to_field(h.to_image(test)) - test)) < .5
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 1.1)
    assert grid._place(image, stripes, ticks, marks, None) is None


def test_one_frame_does_not_confirm_itself_and_one_number_needs_boundary():
    h, image = scene()
    stripes, ticks = grid.grid(image)
    one_frame = readings(h, [50, 60], frames=(12, 12))
    assert grid._place(image, stripes, ticks, one_frame, None) is None
    assert grid._place(image, stripes, ticks, readings(h, [50]), None) is None


def test_goal_stripe_requires_ticks_to_end():
    h, goal = scene(18)
    assert grid._goal_edge(goal, h, NCAA) == NCAA.goal_a
    _, field = scene(18, end_zone=False)
    assert grid._goal_edge(field, h, NCAA) is None


def test_conflicting_frames_cannot_correlate_different_stripes():
    h, _ = scene()
    marks = readings(h, [50], frames=(0,)) + readings(h, [60], frames=(6,))
    assert not list(grid._offsets(h, NCAA, marks, 5))
