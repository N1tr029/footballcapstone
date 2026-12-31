"""Camera motion must follow grass rather than screen-fixed broadcast overlays."""
import cv2
import numpy as np
import pytest

from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.registration.propagate import HopQuality, PropagatedRegistration


@pytest.mark.parametrize("opaque", [True, False])
def test_camera_motion_ignores_a_stationary_scoreboard(opaque):
    rng = np.random.default_rng(8)
    field = np.full((240, 400, 3), (35, 125, 45), dtype=np.uint8)
    noise = rng.integers(-25, 26, (240, 400, 1), dtype=np.int16)
    before = np.clip(field.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    after = cv2.warpAffine(before, np.float32([[1, 0, 8], [0, 1, 3]]), (400, 240))
    for image in (before, after):
        if opaque:
            cv2.rectangle(image, (20, 155), (380, 239), (15, 15, 15), -1)
        for y in (200, 225):
            cv2.putText(image, "SCORE 123456789", (25, y), cv2.FONT_HERSHEY_SIMPLEX,
                        0.65, (255, 255, 255), 2)
    reg = PropagatedRegistration(Homography(np.eye(3)), min_inliers=15,
                                 horizon_frac=0, max_features=400)
    hop, quality = reg._hop(cv2.cvtColor(before, cv2.COLOR_BGR2GRAY),
                            cv2.cvtColor(after, cv2.COLOR_BGR2GRAY), 1,
                            prev_image=before, prev_idx=0)
    assert quality.ok
    assert np.allclose(hop[:2, 2], [8, 3], atol=0.5)


def test_a_failed_hop_keeps_the_last_registered_reference(monkeypatch):
    class Source:
        def frames(self, start, stop, step):
            for i in range(3):
                yield i, np.full((20, 20, 3), i * 50, dtype=np.uint8)

    reg = PropagatedRegistration(Homography(np.eye(3)))
    seen = []

    def hop(previous, current, i, **kwargs):
        seen.append(int(previous[0, 0]))
        return (None if i == 1 else np.eye(3)), HopQuality(i, 30, 30, i != 1)

    monkeypatch.setattr(reg, "_hop", hop)
    reg.build(Source(), 0, 3)
    assert seen == [0, 0]
    assert reg.at(1) is None
    assert reg.at(2) is not None


def test_motion_at_lower_resolution_preserves_full_coordinates_and_later_anchor(monkeypatch):
    class Source:
        def frames(self, start, stop, step):
            for i in range(3):
                yield i, np.zeros((240, 480, 3), dtype=np.uint8)

    reg = PropagatedRegistration(Homography(np.eye(3)), image_size=(480,240), motion_width=240)
    def hop(previous, current, i, **kwargs):
        assert previous.shape == (120, 240)
        return np.array([[1.,0,5],[0,1,1],[0,0,1]]), HopQuality(i, 40, 40, True)
    monkeypatch.setattr(reg, "_hop", hop)
    reg.build(Source(), 0, 3)
    reg.place_on_field(Homography(np.eye(3)), 1, reg.spec)
    for i in range(3):
        assert np.allclose(reg.at(i).to_image([[100,40]]), [[100+10*(i-1),40+2*(i-1)]])
    with pytest.raises(ValueError, match="reference frame"):
        reg.place_on_field(Homography(np.eye(3)), 4, reg.spec)


def test_parallel_hops_retain_source_order_and_recompute_after_gap(monkeypatch):
    from gridiron_tracking.registration.propagate import HopQuality,PropagatedRegistration
    from gridiron_tracking.registration.homography import Homography
    import numpy as np
    class Frames:
        def frames(self, start, stop, step):
            for f in range(start, stop, step):
                yield f, np.zeros((80,128,3),np.uint8)
    def hop(self,a,b,idx,*,prev_idx,**kwargs):
        ok=idx not in (2,3)
        t=np.eye(3);t[0,2]=idx-prev_idx
        return (t if ok else None),HopQuality(idx,10,10,ok)
    monkeypatch.setattr(PropagatedRegistration,'_hop',hop)
    prop=PropagatedRegistration(base=Homography(np.eye(3)),anchor_frame=0,mask_boxes={})
    rep=prop.build(Frames(),0,8,parallel=True)
    assert rep.registered == 6 and [h.frame for h in rep.hops]==list(range(8))
    assert prop.at(4).H[0,2]==4 and prop.at(7).H[0,2]==7


def test_stripe_relock_needs_independent_lines_and_rejects_empty_turf():
    from gridiron_tracking.field import NFL
    from gridiron_tracking.registration.propagate import _stripe_correction

    im = np.full((540, 960, 3), (32, 140, 55), np.uint8)
    initial = Homography(np.array([[25., 0, -1019], [0, -10, 535], [0, 0, 1.]]))
    assert _stripe_correction(im, initial, NFL) is None
    for x in range(45, 80, 5):
        pixel = x * 25 - 1000
        cv2.line(im, (pixel, 0), (pixel, 535), (240, 240, 240), 2)
        if x == 50:
            assert _stripe_correction(im, initial, NFL) is None
    update = _stripe_correction(im, initial, NFL)
    assert update is not None
    fixed = Homography(initial.H @ update)
    assert np.allclose(fixed.to_image([[60, 30]])[0], [500, 235], atol=3)
