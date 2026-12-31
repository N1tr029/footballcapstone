"""Exercise cropped end zones without OCR or recordings from the benchmark."""
from contextlib import nullcontext

import numpy as np
import pytest

from gridiron_tracking import jerseys
from gridiron_tracking.field import NCAA
from gridiron_tracking.registration import corner_grid, paint_auto, stripe_grid, vision
from gridiron_tracking.registration.homography import Homography

cv2 = pytest.importorskip("cv2")


def corner_view(yaw=-.23, *, mirror=False, back=True, middle=False):
    c, s = np.cos(.30), np.sin(.30)
    a, b = np.cos(yaw), np.sin(yaw)
    lens = np.array([[3600., 0., 640.], [0., 3600., 360.], [0., 0., 1.]])
    translate = np.array([[1., 0., -12.5], [0., 1., -NCAA.mid_y], [0., 0., 1.]])
    camera = Homography(lens @ np.array([[a, -b, 0.], [-s*b, -s*a, 0.],
                                         [c*b, c*a, 20/s]]) @ translate)
    image = np.full((720, 1280, 3), (32, 126, 80), np.uint8)

    def stroke(start, end, thickness=3):
        points = np.rint(camera.to_image([start, end])).astype(np.int32)
        cv2.line(image, *points, (222, 222, 222), thickness)

    for x in range(10, 41):
        if x % 5 == 0:
            stroke((x, 0), (x, NCAA.width))
        else:
            near, far = NCAA.hashes
            stroke((x, far), (x, far+2/3))
            if x < 15:  # Only four unobscured ticks on the near row.
                stroke((x, near), (x, near-2/3))
    if back:
        stroke((0, 0), (0, NCAA.width))
    if middle:
        stroke((5, 0), (5, NCAA.width))
    stroke((-12, NCAA.width+1.1), (40, NCAA.width+1.1), 24)
    if mirror:
        image = cv2.flip(image, 1)
        camera = Homography(np.array([[-1, 0, 1279], [0, 1, 0], [0, 0, 1]]) @ camera.H
                            @ np.array([[-1, 0, NCAA.length], [0, 1, 0], [0, 0, 1]]))
    return camera, image


@pytest.mark.parametrize("yaw, mirror", [(-.18, False), (-.23, True)])
def test_measured_corner_with_only_four_near_hashes(monkeypatch, yaw, mirror):
    camera, image = corner_view(yaw, mirror=mirror)
    # No incidental paint in the shifted control on synthetic turf.
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    fit = corner_grid._fit(image, stripe_grid.grid(image)[0])
    assert fit.spec == NCAA and fit.evidence["hashCounts"][1] == 4
    assert fit.evidence["goalEdge"] == (NCAA.goal_b if mirror else NCAA.goal_a)
    held_out = np.array([[6., 36.], [11., 24.], [18., 30.]])
    if mirror:
        held_out[:, 0] = NCAA.length-held_out[:, 0]
    recovered = fit.homography.to_field(camera.to_image(held_out))
    assert np.max(abs(recovered-held_out)) < .25


def test_crop_requires_actual_back_line_and_unpainted_end_zone(monkeypatch):
    _, image = corner_view()
    stripes, _ = stripe_grid.grid(image)
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    assert not corner_grid._fit(corner_view(back=False)[1], stripes)
    assert not corner_grid._fit(corner_view(middle=True)[1], stripes)
    assert not corner_grid._fit(image, stripes, "nfl")
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 1.1)
    assert not corner_grid._fit(image, stripes)


def test_corner_requires_motion_consistency_without_ocr(monkeypatch, tmp_path):
    _, image = corner_view()
    monkeypatch.setattr(jerseys, "native_binary", lambda *_: None)
    monkeypatch.setattr(jerseys, "native_session", lambda *_: nullcontext(None))
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    frames = {3: image, 4: image.copy()}
    motion = np.eye(3)
    monkeypatch.setattr(paint_auto, "image_registration", lambda *_: motion)
    fit = stripe_grid.calibrate(frames, {}, fps=5, cache_dir=tmp_path)
    assert fit.frame == 3 and fit.evidence["confirmingSourceFrame"] == 4
    motion[0, 2] = 125
    assert not stripe_grid.calibrate(frames, {}, fps=5, cache_dir=tmp_path)
    assert not stripe_grid.calibrate({3: image}, {}, fps=5, cache_dir=tmp_path)
