"""Recovery depends on two adjacent photos and an unambiguous supported flight."""
from types import SimpleNamespace

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
from gridiron_tracking import ball_motion as bm
from gridiron_tracking.registration.homography import Homography


def _fixture():
    ground = np.full((400,640,3),(50,130,55),np.uint8)
    frames = {i:ground.copy() for i in range(3)}
    cv2.circle(frames[1],(400,220),5,(23,36,51),-1)
    cv2.circle(frames[2],(416,220),5,(23,36,51),-1)
    camera = SimpleNamespace(at=lambda f: Homography(np.diag([24.,24.,1.])))
    boxes = {1:[[337,120,404,310]]}
    arc = []
    for f in range(2,10):
        x = 400+(f-1)*16
        arc.append(bm.Sighting(f,(x,220),(x/24,220/24),(x-7,213,x+7,227),.85))
    return arc,frames,boxes,camera,30.


def test_small_moving_component_at_player_edge_can_extend_a_flight():
    arc, frames, boxes, camera, fps = _fixture()
    before = [f.copy() for f in frames.values()]
    point = bm._preflight(arc,frames,boxes,camera,fps)
    assert point.frame == 1 and point.pixel == (400,220)
    assert all(np.array_equal(a,b) for a,b in zip(before,frames.values()))


@pytest.mark.parametrize("alteration", [
    "missing_before","missing_after","stationary_before","stationary_after","no_pixels","wrong_location",
    "not_on_grass","inside_player","no_mask","no_calibration","short","gap","not_smooth",
])
def test_one_sided_motion_or_weak_support_is_not_a_release(alteration):
    arc, frames, boxes, camera, fps = _fixture()
    if alteration == "missing_before":
        frames.pop(0)
    elif alteration == "missing_after":
        frames.pop(2)
    elif alteration == "stationary_before":
        frames[0] = frames[1]
    elif alteration == "stationary_after":
        frames[2] = frames[1]
    elif alteration == "no_pixels":
        frames[1] = frames[0]
    elif alteration == "wrong_location":
        frames[1] = np.roll(frames[1],10,axis=1)
    elif alteration == "not_on_grass":
        frames[1][:] = (225,225,225)
        cv2.circle(frames[1],(400,220),5,(23,36,51),-1)
    elif alteration == "inside_player":
        boxes[1] = [[350,120,450,310]]
    elif alteration == "no_mask":
        boxes.clear()
    elif alteration == "no_calibration":
        camera = SimpleNamespace(at=lambda _: None)
    elif alteration == "short":
        arc = arc[:6]
    elif alteration == "gap":
        del arc[1]
    elif alteration == "not_smooth":
        arc[3].field = (4,11)
    assert bm._preflight(arc,frames,boxes,camera,fps) is None


def test_two_to_one_scaling_preserves_active_colour_and_motion_pixels(monkeypatch):
    image = np.random.default_rng(1).integers(0,256,(1080,1920,3),np.uint8)
    expected = cv2.resize(image,(960,540))
    camera = SimpleNamespace(at=lambda f: Homography(np.eye(3)))
    seen = []
    def check(image, *_args, **_kwargs):
        seen.append(True)
        assert np.array_equal(image[50:419],expected[50:419])
        return []
    monkeypatch.setattr(bm,"candidates",check)
    monkeypatch.setattr(bm,"_moving",lambda *_: (None,[]))
    bm.measure({0:image},{},camera)
    assert seen
