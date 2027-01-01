"""Automatic calibration must recover a metric field or explicitly decline."""

import numpy as np
import pytest

from gridiron_tracking import field
from gridiron_tracking.detect.synthetic import sideline_camera
from gridiron_tracking.registration.auto_field import FieldNotFound, estimate_field
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.synth_video import _draw_field

cv2 = pytest.importorskip("cv2")


def _view(spec=field.NCAA, *, x=35, y=-20, height=22, focal=1200, aim=51):
    camera = sideline_camera(
        image_size=(960, 540),
        x=x,
        y=y,
        height=height,
        look_at=(aim, spec.mid_y),
        focal_px=focal,
    )
    image = np.zeros((540, 960, 3), np.uint8)
    _draw_field(cv2, image, camera, spec)
    return camera, image


def _position_errors(camera, result):
    # Probe visible turf between painted lines. The simulator's y increases
    # away from the lens, while the estimator follows the Studio screen axes.
    xy = np.array([(x, y) for x in range(12, 110, 5) for y in range(4, 52, 5)], float)
    uv = camera.homography.to_image(xy)
    visible = ((uv >= 0) & (uv < [960, 540])).all(axis=1)
    target = xy[visible]
    target[:, 1] = field.WIDTH - target[:, 1]
    predicted = Homography(np.array(result.matrix)).to_field(uv[visible])
    delta = predicted - target
    if result.relative:
        # Permit only a whole-stripe translation, no scale, rotation, or y correction.
        delta[:, 0] -= 5 * np.round(np.median(delta[:, 0]) / 5)
    return np.linalg.norm(delta, axis=1)


@pytest.mark.parametrize(
    "spec,name,kwargs",
    [
        (field.NFL, "nfl", {"x": 60, "y": -25, "height": 12, "focal": 1100, "aim": 60}),
        (field.NCAA, "college", {}),
        (field.HIGH_SCHOOL, "high_school", {"x": 50, "height": 19, "focal": 960, "aim": 44}),
        (field.NFL, "nfl", {"x": 54, "height": 35, "focal": 1100, "aim": 70}),
        (field.NFL, "nfl", {"x": 54, "y": -26, "height": 18, "focal": 1850, "aim": 60}),
    ],
)
def test_side_view_auto_level_and_metric_map_without_assuming_midfield(spec, name, kwargs):
    cam, img = _view(spec, **kwargs)
    result = estimate_field({44: img})
    assert result.frame == 44 and result.relative
    assert result.level == name and result.line_count >= 5
    assert result.rms_yards < 0.25
    assert any("absolute yard line" in s for s in result.warnings)
    assert np.percentile(_position_errors(cam, result), 95) < 0.35


def test_both_goals_visible_fix_absolute_origin():
    cam, img = _view(field.NFL, x=60, y=-85, height=50, focal=820, aim=60)
    result = estimate_field({0: img})
    assert result.line_count == 21 and not result.relative
    assert np.percentile(_position_errors(cam, result), 95) < 0.35


def test_hash_rows_still_set_the_scale_with_both_sidelines_cropped():
    camera, image = _view()
    result = estimate_field({0: image[170:480]})
    assert result.method == "yard_stripes_hashes" and result.level == "college"
    landmarks = np.array([[50.0, 22.0], [60.0, 28.0], [55.0, 23.0]])
    uv = camera.homography.to_image(landmarks) - [0.0, 170.0]
    xy = Homography(np.array(result.matrix)).to_field(uv)
    np.testing.assert_allclose(np.diff(xy[:, 0]), np.diff(landmarks[:, 0]), atol=0.3)
    np.testing.assert_allclose(xy[:, 1], field.WIDTH - landmarks[:, 1], atol=0.3)


def test_partial_occlusion_jpeg_and_selection_of_actual_anchor():
    cam, img = _view()
    img[135:420, 390:502] = (98, 40, 25)
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 77])
    assert ok
    result = estimate_field({5: np.zeros_like(img), 7: cv2.imdecode(jpg, cv2.IMREAD_COLOR)})
    assert result.frame == 7
    assert np.percentile(_position_errors(cam, result), 95) < 0.4


def test_stripes_alone_cannot_determine_both_axes():
    img = np.full((360, 640, 3), [35, 112, 46], np.uint8)
    for x in range(40, 610, 60):
        cv2.line(img, (x, 0), (x, 359), (242, 242, 242), 3)
    with pytest.raises(FieldNotFound):
        estimate_field({0: img}, level="nfl")


def test_incompatible_level_and_mixed_evidence_declined():
    _, college = _view()
    _, pro = _view(field.NFL)
    with pytest.raises(FieldNotFound):
        estimate_field({1: college}, level="nfl")
    with pytest.raises(FieldNotFound):
        estimate_field({1: college, 2: pro})


@pytest.mark.parametrize("frames", [{}, {1: np.zeros((120, 200, 3), np.uint8)}, {0: None}])
def test_no_visible_field_requires_image_mode_or_manual_landmarks(frames):
    with pytest.raises(FieldNotFound):
        estimate_field(frames)
