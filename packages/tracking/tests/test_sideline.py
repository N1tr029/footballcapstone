"""The sideline is independent of downfield paint agreement."""

import numpy as np
import pytest

from gridiron_tracking.field import NCAA
from gridiron_tracking.registration import vision
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.registration.propagate import PropagatedRegistration
from gridiron_tracking.registration.sideline import refine_width, sideline_offset


def _map(x_scale=10.):
    return Homography(np.array([[x_scale, 0., 600-60*x_scale],
                                [0., -10., 620.], [0., 0., 1.]]))


def _pitch(near=None, far=None, turf=(55, 110, 70)):
    image = np.full((800, 1200, 3), turf, dtype=np.uint8)
    if far is not None:
        y = round(620-10*(NCAA.width+far))
        image[y-16:y] = 225
    if near is not None:
        y = round(620+10*near)
        image[y:y+16] = 225
    return image


@pytest.mark.parametrize("side,offset,color", [
    ("near", -1.7, (40, 39, 148)),
    ("far", 2.2, (47, 65, 60)),
    ("far", -2.8, (50, 105, 73)),
])
def test_detect_inner_boundary_even_on_colored_end_zones(side, offset, color):
    image = _pitch(turf=color, **{side: offset})
    image[:, 240:530] = 23  # obstruction
    assert sideline_offset(image, _map(), NCAA) == pytest.approx(offset, abs=.15)


def test_ignore_team_area_and_conflicting_boundaries():
    image = _pitch(far=-1.8)
    y = round(620-10*(NCAA.width-1.8))
    image[y-16:y-1] = (81, 60, 59)
    image[y-38:y-27] = 255
    assert sideline_offset(image, _map(), NCAA) == pytest.approx(-1.8, abs=.15)
    assert sideline_offset(_pitch(far=1.5, near=-1.5), _map(), NCAA) is None
    assert sideline_offset(_pitch(), _map(), NCAA) is None
    partial = _pitch()
    partial[95:105, 200:230] = 255
    assert sideline_offset(partial, _map(), NCAA) is None


def test_no_correction_from_short_or_inconsistent_evidence():
    maps = {f: _map().H for f in range(25)}
    for samples in [[1.2, 1.2, 1.2], [1., 1., -2., 1.], [.1, .3, .2, .3]]:
        offsets = {i*4: d for i, d in enumerate(samples)}
        assert refine_width(maps, offsets, NCAA, 4) == 0
    assert all(np.array_equal(h, _map().H) for h in maps.values())


def test_occlusion_cannot_create_a_scale_pulse_or_cross_motion_holes():
    maps = {f: _map().H for f in range(72) if f != 60}
    offsets = {f: -2. for f in (0, 4, 8, 12, 44, 48, 52, 56, 64, 68)}
    assert refine_width(maps, offsets, NCAA, 4) == 60
    assert np.allclose(maps[0], maps[28])
    assert 60 not in maps
    assert np.array_equal(maps[61], _map().H)


def test_zoom_rechecks_width_without_moving_center_or_stripes(monkeypatch):
    reg = PropagatedRegistration(_map(), spec=NCAA, image_size=(1200, 800))
    image = _pitch(far=-2.5)
    frames = {f: image for f in range(13)}
    reg._H = {f: _map(10+f*.1).H for f in frames}
    # A perfect stripe score cannot check lateral scale.
    monkeypatch.setattr(vision, "paint_alignment", lambda *a: 20.)
    reg.resnap(frames, stride=4)
    for f in frames:
        before, after = _map(10+f*.1), reg.at(f)
        points = [[45., NCAA.mid_y], [63., NCAA.mid_y]]
        assert np.allclose(before.to_image(points), after.to_image(points))
        marks = [[325., 112.], [910., 112.]]
        assert np.allclose(before.to_field(marks)[:, 0], after.to_field(marks)[:, 0])
        assert np.allclose(after.to_field(marks)[:, 1], NCAA.width, atol=.15)


def test_temporal_fit_protects_supported_alignment_and_rejects_discontinuity():
    maps = {f: _map().H for f in range(49)}
    aligned = {k: -.1 for k in range(0, 16, 4)}
    jump = {k: -2. for k in range(16, 32, 4)}
    assert refine_width(maps, aligned | jump, NCAA, 4) == 0
    drift = {k: -1.4 for k in range(32, 49, 4)}
    assert refine_width(maps, aligned | drift, NCAA, 4) > 0
    assert np.array_equal(maps[12], _map().H)
    assert not np.array_equal(maps[40], _map().H)
