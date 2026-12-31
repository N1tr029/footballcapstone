"""Image preparation is independent of camera, roster and detector chunk boundaries."""
from types import SimpleNamespace

import numpy as np

from gridiron_tracking import auto_identity, flow_identity as flow, identity
from gridiron_tracking.detect import Detection
from gridiron_tracking.detect.color import kit_color, kit_colors


def test_batch_colours_match_scalar_crops_including_occlusions():
    rng = np.random.default_rng(91)
    image = rng.integers(0, 256, (360,640,3), np.uint8)
    image[:,:125] = [0,150,0]
    boxes = [Detection(0, x, y, x+w, y+h) for x,y,w,h in
             rng.uniform([-70,-40,1,1], [640,380,110,150], size=(31,4))]
    boxes.extend([Detection(0,3,35,86,180), Detection(0,400,310,439,406)])
    assert kit_colors(image, []) == []
    for batch in (boxes, [Detection(0,0,0,640,360)]*8):
        actual = kit_colors(image, batch)
        assert len(actual) == len(batch)
        for detection, estimate in zip(batch, actual):
            expected = kit_color(image, detection)
            if expected is None:
                assert estimate is None
            else:
                np.testing.assert_array_equal(estimate, expected)


def test_streamed_features_preserve_assignments_after_cuts_and_gaps():
    frames = {f: np.zeros((96,180,3), np.uint8) for f in (60,63,66,69,72,75)}
    boxes = {}
    for f, image in frames.items():
        image[10:65,10:30] = 230
        image[10:65,80:100] = 30
        boxes[f] = [Detection(f,x,10,x+20,65) for x in (10,80,130)]
    prepared = {}
    for f in frames:
        prepared.update(auto_identity.prepare_association(frames, {f:boxes[f]}, 30, sample=list(frames)))
    assert set(prepared[63]["motion"]) == {60,66}
    # A sideline cut, a missed crop and a fully occluded frame happen after preparation.
    kept = {f: row[:2] for f,row in boxes.items()}
    kept[66].pop()
    kept[72] = []
    roster = {"a":SimpleNamespace(team="A"), "b":SimpleNamespace(team="B")}
    camera = SimpleNamespace(to_field=lambda f,xy:np.asarray(xy)/10.)
    args = (frames,kept,camera,roster,63,30,lambda _:None)
    tracked, checks = flow.associate(*args, prepared=prepared)
    assert (tracked, checks) == flow.associate(*args)
    assert set(tracked[66]) == {"a"} and not tracked[72]
    assert all(b[0] != 130 for people in tracked.values() for b in people.values())


def test_uncached_and_dormant_searches_share_one_exact_pass(monkeypatch):
    a,b,c = [(x,1,x+8,20) for x in (1,20,40)]
    prepared = {2:{"motion":{5:{a:b}}}}
    calls = []
    def estimate(frames, previous, current, boxes):
        calls.append(boxes)
        return boxes
    monkeypatch.setattr(flow, "_flow_boxes", estimate)
    assert flow._prepared_flow({},2,5,[a,b,c],prepared) == [b,b,c]
    assert calls == [[b,c]]
    assert prepared == {2:{"motion":{5:{a:b}}}}


def test_dormant_translation_in_source_pixels():
    image = np.random.default_rng(2).integers(0,256,(720,960,3),np.uint8)
    frames = {0:image,1:np.roll(image,(4,8),axis=(0,1))}
    box = (320.,260.,440.,530.)
    actual = identity._flow_boxes(frames, 0, 1, [box])[0]
    np.testing.assert_allclose(np.subtract(actual,box), [8.,4.,8.,4.], atol=.4)
    frames[2] = np.roll(image,(8,16),axis=(0,1))
    pyramid = {}
    coarse = identity._flow_boxes(frames, 0, 1, [box], coarse=True, pyramid=pyramid)[0]
    np.testing.assert_allclose(np.subtract(coarse,box), [8.,4.,8.,4.], atol=.4)
    middle = pyramid[1,0]
    identity._flow_boxes(frames, 1, 2, [coarse], coarse=True, pyramid=pyramid)
    assert pyramid[1,0] is middle and {f for f,_ in pyramid} == {1,2}


def test_only_missing_observations_use_the_coarse_search(monkeypatch):
    a,b,c = [(x,1,x+8,20) for x in (1,20,40)]
    prepared = {2:{"motion":{5:{a:b}}}}
    calls = []
    def estimate(frames, previous, current, boxes, *, coarse=False):
        calls.append((boxes,coarse))
        return boxes
    monkeypatch.setattr(flow, "_flow_boxes", estimate)
    assert flow._prepared_flow({},2,5,[a,b,c],prepared,[2,2,1]) == [b,b,c]
    assert calls == [([b],False),([c],True)]
    assert prepared == {2:{"motion":{5:{a:b}}}}
