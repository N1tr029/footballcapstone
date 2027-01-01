"""Regression checks for paint calibration with bounded image lookahead."""
from threading import get_ident

import numpy as np
import pytest

from gridiron_tracking.registration import lines, propagate, sideline, vision
from gridiron_tracking.registration.homography import Homography


@pytest.mark.parametrize("serial", [True, False])
def test_lookahead_stays_bounded_and_reads_only_on_decoder_thread(monkeypatch, serial):
    monkeypatch.setenv("HINDSIGHT_SERIAL_TRACKING", "1" if serial else "0")
    owner = get_ident()
    reads = []
    class Decoder:
        def __getitem__(self, k):
            assert get_ident() == owner
            reads.append(k)
            return k

    keys = [1, 5, 8, 30, 33, 97]
    def measure(k, image):
        assert (get_ident() == owner) == serial
        return image * 2

    work = propagate._checked_frames(Decoder(), keys, measure)
    for n, k in enumerate(keys):
        assert next(work) == (k, k, k * 2)
        assert len(reads) <= n + (1 if serial else 2)
    assert list(work) == []
    assert reads == keys


@pytest.mark.parametrize("accept", [True, False])
def test_pan_reuses_only_scores_for_selected_projection(monkeypatch, accept):
    reg = propagate.PropagatedRegistration(Homography(np.eye(3)), image_size=(320, 180))
    frames = dict(enumerate(range(13)))
    for k in frames:
        if k != 6:  # Missing motion at one sampled key.
            reg._H[k] = np.array([[1., 0., -8.*k], [0., 1., 0.], [0., 0., 1.]])
    step = np.eye(3)
    step[0, 2] = 1.

    def correction(k, h, spec):
        # One failed stripe estimate after two good corrections retains
        # the preceding residual, even at the far side of a motion gap.
        return None if k == 8 else step
    bands = []
    def band(k):
        bands.append(k)
        return k
    def check(k, h, spec):
        adjusted = h.H[0, 2] != -8.*k
        return 9. if adjusted == accept else 1.
    def anchor_only(k, h, spec):
        assert k == 0, "other scores should already exist"
        return 9.

    monkeypatch.setattr(propagate, "_stripe_correction", correction)
    monkeypatch.setattr(vision, "_alignment_band", band)
    monkeypatch.setattr(vision, "_score_paint", check)
    monkeypatch.setattr(vision, "paint_alignment", anchor_only)
    monkeypatch.setattr(vision, "snap_to_paint", lambda *a, **kw: pytest.fail("wrong score reused"))
    monkeypatch.setattr(sideline, "sideline_offset", lambda *a: None)
    monkeypatch.setattr(sideline, "refine_width", lambda *a: 0)
    result = reg.resnap(frames, stride=2)
    assert sorted(bands) == [2, 4, 8, 10, 12]
    assert result["frames"] == 0 and reg.at(6) is None
    assert reg.at(12).H[0, 2] == -96. + (4 if accept else 0)


def test_turf_shortcut_requires_a_strict_majority_and_preserves_ties():
    import cv2

    empty = np.zeros((100, 160), np.uint8)
    center = empty.copy()
    center[30:70, 60:100] = 255
    diagonal = center.copy()
    diagonal[10:30, 40:60] = 255
    diagonal[70:90, 100:120] = 255
    tie = center.copy()
    tie[:40, :40] = 255
    corner = tie.copy()
    corner[40:60, :40] = 255
    perimeter = np.full_like(center, 255)
    perimeter[20:80, 20:140] = 0
    perimeter |= center
    for mask in (empty, center, diagonal, tie, corner, perimeter, 255 - center):
        n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        expected = np.zeros_like(mask)
        if n > 1:
            expected[labels == 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])] = 255
        assert np.array_equal(lines._largest_turf(mask.copy()), expected)


def test_joint_paint_mask_matches_independent_passes():
    rng = np.random.default_rng(72)
    image = rng.integers(0, 256, (192, 368, 3), dtype=np.uint8)
    image[30:160, 55:325] = [45, 110, 60]
    image[30:160, 120:125] = [240, 239, 245]
    image[82:93, 120:125] = [200, 22, 34]
    expected = lines.paint_mask(image, lines.turf_mask(image))
    assert np.array_equal(lines._turf_and_paint(image)[1], expected)


def test_turf_height_matches_pixel_percentiles_with_gaps_and_sparse_edges():
    rng = np.random.default_rng(73)
    mask = np.zeros((140, 256), np.uint8)
    assert lines._turf_span(mask) is None
    mask[4] = 255
    mask[32:80] = 255
    mask[139] = 255
    assert lines._turf_span(mask) == tuple(np.percentile(np.nonzero(mask)[0], [2, 98]))
    for _ in range(50):
        sample = (rng.random(mask.shape) < .4).astype(np.uint8) * mask
        assert lines._turf_span(sample) == tuple(np.percentile(np.nonzero(sample)[0], [2, 98]))


def test_shared_paint_distinguishes_identical_number_insets_by_hashes(monkeypatch):
    from gridiron_tracking.field import HIGH_SCHOOL
    from gridiron_tracking.registration import paint_auto

    images = {i: np.full((200, 500, 3), i, np.uint8) for i in range(7)}
    stripes = [lines.FieldLine(i, 100*i, 100*i, 0, 200, 600) for i in range(5)]
    masks = []

    def labels(image, *args, **kwargs):
        number, x = (40, 100) if image[0, 0, 0] else (30, 300)
        return [{"number": number, "pixel": [x, 70]}], [[100., 70.], [300., 70.]], stripes

    def fit(image, h, spec, **kwargs):
        masks.append(kwargs["masks"])
        return h, 7.

    peaks = (np.array(HIGH_SCHOOL.hashes), np.array([12, 14]), [0, 1])
    monkeypatch.setattr(paint_auto, "number_candidates", labels)
    monkeypatch.setattr(paint_auto, "far_sideline", lambda _: (0., 10.))
    monkeypatch.setattr(paint_auto, "image_registration", lambda *a: np.eye(3))
    monkeypatch.setattr(paint_auto, "_hash_peaks", lambda *a: peaks)
    monkeypatch.setattr(vision, "sanity_problems", lambda *a, **kw: [])
    monkeypatch.setattr(vision, "snap_to_paint", fit)
    monkeypatch.setattr(vision, "turf_overlap", lambda *a, **kw: .95)
    result = paint_auto._calibrate(images, {}, 30, None, None, lambda _: None)
    assert len(masks) == 2 and masks[0] is masks[1]
    assert result.spec == HIGH_SCHOOL
    assert result.evidence["hashSupport"] == {"NFL": 0, "NCAA": 0, "NFHS": 12}


def test_quick_sideline_retries_low_contrast_candidate_at_full_resolution(monkeypatch):
    from gridiron_tracking.registration import paint_auto
    angles = []

    def candidate(paint, turf, theta):
        angles.append(theta)
        return (.4, .1, 11.) if len(angles) == 1 else (.8, .08, 12.)

    monkeypatch.setattr(paint_auto, "_sideline_candidate", candidate)
    line = paint_auto.far_sideline(np.zeros((128, 256, 3), np.uint8), quick=True)
    assert line == (.08, 12.)
    assert angles == [np.pi / 900, np.pi / 1800]


@pytest.mark.parametrize("weak", [2,3])
def test_short_pan_checks_three_possible_recoveries(monkeypatch, weak):
    reg = propagate.PropagatedRegistration(Homography(np.eye(3)), image_size=(320,180))
    frames = dict(enumerate(range(8)))
    for k in frames:
        reg._H[k] = np.array([[1., 0., -10.*k], [0.,1.,0.], [0.,0.,1.]])
    step = np.eye(3)
    step[0,2] = .1
    calls = []
    def correction(k, h, spec):
        calls.append(k)
        return step
    def score(k, h, spec):
        if k == 7:
            return float("nan")
        if k <= weak and h.H[0,2] == -10.*k:
            return 2.
        return 9.
    monkeypatch.setattr(vision, "_alignment_band", lambda frame: frame)
    monkeypatch.setattr(vision, "_score_paint", score)
    monkeypatch.setattr(propagate, "_stripe_correction", correction)
    scores = reg._follow_pan(frames, sorted(frames), reg.spec, None)
    assert sorted(scores) == list(range(1,8))
    assert np.isnan(scores[7])
    if weak == 2:
        assert calls == [] and scores[1] == 2. and reg.at(1).H[0,2] == -10.
    else:
        assert calls == list(range(1,8)) and scores[1] == 9.
        assert reg.at(1).H[0,2] == pytest.approx(-9.9)


def test_camera_cursor_keeps_serial_mask_coordinates(monkeypatch):
    from gridiron_tracking.detection_stream import MotionMasks
    count = 18
    class Source:
        def frames(self, start, stop, step):
            for i in range(start,stop,step):
                yield i, np.zeros((50,60,3), np.uint8)
    def fake_turf(image):
        return np.full(image.shape[:2],255,np.uint8)
    monkeypatch.setattr(lines,"turf_mask",fake_turf)
    seen=[]
    def collect(gray,mask,maximum):
        seen.append(mask.copy())
        return np.array([[[0.,0.]]],np.float32)
    monkeypatch.setattr(propagate,"_field_corners",collect)
    # Simulate a successful hop without needing features in a solid image.
    import cv2
    monkeypatch.setattr(cv2,"calcOpticalFlowPyrLK",lambda a,b,p,*args,**kw:
                        (p.copy(),np.ones((len(p),1),np.uint8),None))
    monkeypatch.setattr(cv2,"findHomography",lambda a,b,*args,**kw:
                        (np.eye(3),np.ones((len(a),1),np.uint8)))
    masks=MotionMasks({i:i for i in range(count)})
    from types import SimpleNamespace
    for i in range(count):
        masks.queue.put((i,[SimpleNamespace(x1=i+1,y1=24,x2=i+3,y2=25)]))
    masks.queue.put(None)
    reg=propagate.PropagatedRegistration(Homography(np.eye(3)),min_inliers=1,mask_boxes=masks)
    reg.build(Source(),0,count,parallel=True)
    expected=[]
    for i in range(count-1):
        m=np.zeros((50,60),np.uint8)
        m[17:40]=255
        cv2.rectangle(m,(i-5,18),(i+9,31),0,-1)
        expected.append(m.tobytes())
    assert sorted(row.tobytes() for row in seen) == sorted(expected)
    assert len(reg._H)==count
