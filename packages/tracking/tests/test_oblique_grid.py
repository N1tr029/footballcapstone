"""Generate unrelated camera poses and check held-out ground coordinates."""
import numpy as np
import pytest

from gridiron_tracking.field import NCAA
from gridiron_tracking.registration import stripe_grid as grid, vision
from gridiron_tracking.registration.homography import Homography

cv2 = pytest.importorskip("cv2")

def field_view(x, yaw, focal=1550):
    c, s = np.cos(.4), np.sin(.4)
    a, b = np.cos(yaw), np.sin(yaw)
    lens = np.array([[focal, 0., 640.], [0., focal, 360.], [0., 0., 1.]])
    translate = np.array([[1., 0., -x], [0., 1., -NCAA.mid_y], [0., 0., 1.]])
    camera = Homography(lens @ np.array([[a, -b, 0.], [-s*b, -s*a, 0.],
                                        [c*b, c*a, 27 / s]]) @ translate)
    image = np.full((720, 1280, 3), (38, 112, 60), np.uint8)
    corners = [[110, 0], [120, 0], [120, NCAA.width], [110, NCAA.width]]
    cv2.fillConvexPoly(image, np.rint(camera.to_image(corners)).astype(np.int32), (45, 45, 160))

    def stroke(u, y1, y2):
        points = np.rint(camera.to_image([[u, y1], [u, y2]])).astype(int)
        cv2.line(image, *points, (215, 220, 215), 2)
    for u in range(10, 111):
        if u % 5 == 0:
            stroke(u, 0, NCAA.width)
        else:
            for edge, sign in zip(NCAA.hashes, (1, -1)):
                stroke(u, edge, edge + sign * 2 / 3)
    return camera, image


def number_marks(camera, positions):
    return [dict(number=50 - abs(x-60), frame=frame, row="far",
                 referencePixel=camera.to_image([[x, NCAA.width-NCAA.number_inset-1]])[0].tolist())
            for frame in (0, 6) for x in positions]


@pytest.mark.parametrize("yaw", [.55, .65])
def test_oblique_hash_rows_recover_projected_field(monkeypatch, yaw):
    camera, image = field_view(60, yaw, 1500)
    stripes, ticks, edge = grid._alternate_grid(image)
    assert not edge and len(stripes) >= 5 and len(ticks) == 2
    # Pure synthetic turf has no incidental paint for the shifted control.
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    fit = grid._place(image, stripes, ticks, number_marks(camera, [40, 50]), None)
    assert fit and fit.spec == NCAA
    held_out = [[52., 24.], [56., 31.], [62., 18.]]
    recovered = fit.homography.to_field(camera.to_image(held_out))
    assert np.max(np.abs(recovered - held_out)) < .5


def test_boundary_requires_repeated_number_and_correct_end(monkeypatch):
    camera, image = field_view(110, 0., 2800)
    lines, hashes, edge = grid._alternate_grid(image)
    assert edge == "right" and len(lines) == 4
    marks = number_marks(camera, [100])
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 3.)
    fit = grid._place(image, lines, hashes, marks, None, extended=edge)
    assert fit and fit.spec == NCAA
    assert fit.evidence["goalEdge"] == NCAA.goal_b
    points = [[98, 21], [105, 30], [109, 33]]
    assert np.max(abs(fit.homography.to_field(camera.to_image(points))-points)) < .5
    assert not grid._place(image, lines, hashes, marks[:1], None, extended=edge)
    assert not grid._place(image, lines, hashes, marks, None, extended="left")
    assert not grid._place(np.zeros_like(image), lines, hashes, marks, None, extended=edge)
    monkeypatch.setattr(vision, "paint_alignment", lambda *_: 1.2)
    assert not grid._place(image, lines, hashes, marks, None, extended=edge)


def test_large_ocr_box_requires_character_height_and_no_player_overlap(monkeypatch):
    from gridiron_tracking import jerseys

    def read(*args, **kwargs):
        return [dict(number=n, confidence=1., x=.5, y=.25, width=.22, height=h)
                for n, h in [(10, .05), (30, .2)]]

    image = np.zeros((720, 1280, 3), np.uint8)
    monkeypatch.setattr(jerseys, "read_crop", read)
    assert {m["number"] for m in grid._read_numbers(image, [], True)} == {30}
    assert not list(grid._read_numbers(image, [[0, 0, 1280, 720]], True))
