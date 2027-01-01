"""Secondary matches need actual proposals plus independent track evidence."""
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import flow_identity as flow
from gridiron_tracking.detect import Detection

cv2 = pytest.importorskip("cv2")
KITS = {"light": np.array([200.,128.,128.,256.,256.]), "dark": np.array([50.,128.,128.,256.,256.])}


def test_panning_reentry_is_bounded_and_unambiguous():
    old, edge, one, two = (0,12,38,100), (5,10,46,100), (70,10,110,105), (100,10,150,105)
    def recover(color="dark", score=.75, duplicate=False, x=34.):
        obs = {0: [(np.array([31.,15.]), old, KITS["dark"], .85)],
               15: [(np.array([x,15.]), edge, KITS.get(color), .07)],
               16: [(np.array([34.1,15.]), one, KITS["dark"], .6)],
               17: [(np.array([34.2,15.]), two, KITS["dark"], score)]}
        tracks = {0:{"p":old},15:{},16:{"p":one},17:{"p":two}}
        if duplicate:
            obs[15].append((np.array([x,15.1]), (6,10,44,101), KITS["dark"], .05))
        flow._recover_gaps(tracks,obs,["p"],["dark"],KITS,10.,220)
        return tracks[15]
    assert recover() == {"p":edge}
    assert recover("light") == recover(None) == recover(score=.25) == {}
    assert recover(x=31.) == recover(duplicate=True) == {}


def test_only_distinct_crossing_with_anchored_teammate_can_use_nested_crop(monkeypatch):
    frames = {i:np.zeros((160,250,3),np.uint8) for i in (0,2,3)}
    mapper = SimpleNamespace(to_field=lambda f,x:np.asarray(x)/45.)
    def box(x):
        return (x-25,30,x+25,130)
    def recover(*, crossing=True, held=True, kit="light", score=.8):
        first, last, fixed = box(150 if crossing else 60), box(60), box(105)
        runner = box(90)
        monkeypatch.setattr(flow,"kit_color",lambda image,d:KITS.get(kit))
        tracks = {0:{"p":first,"q":fixed},2:{"q":fixed},3:{"p":last,"q":fixed}}
        obs = {i:[(np.asarray([(b[0]+b[2])*.5,b[3]])/45.,b,KITS["light"],score)
                  for b in v.values()] for i,v in tracks.items()}
        if not held:
            obs[2].clear()  # neighbor was recovered outside the deduplicated set
        raw = {2:[Detection(2,*runner,.07)]}
        flow._recover_overlaps(tracks,frames,obs,raw,mapper,["p","q"],["light","light"],KITS,10.)
        assert tracks[2]["q"] == fixed
        return tracks[2].get("p")
    assert recover() == box(90)
    assert recover(crossing=False) is None
    assert recover(held=False) is None
    assert recover(kit="dark") is None
    assert recover(kit=None) is None
    assert recover(score=.15) is None


def test_shortened_isolated_crop_needs_matching_upper_uniform():
    anchor, short, other = (80,20,130,120), (80,45,130,120), (175,10,210,120)
    frames = {i:np.full((150,250,3),210,np.uint8) for i in (0,1,2)}
    mapper = SimpleNamespace(to_field=lambda f,x:np.asarray(x)/50.)
    def recover(jersey, near=other):
        frames[1][45:64,80:130]=jersey
        tracks = {0:{"p":anchor}, 1:{"q":near}, 2:{"p":anchor}}
        obs = {i:[(np.array([2.1,2.4]),anchor,KITS["dark"],.85)] for i in (0,2)}
        raw = {1:[Detection(1,*short,.2)]}
        flow._recover_overlaps(tracks,frames,obs,raw,mapper,["p"],["dark"],KITS,10.)
        return tracks[1].get("p")
    assert recover(35) == short
    assert recover(215) is None
    assert recover(35,near=short) is None


def test_mixed_contact_requires_continuous_kit_and_both_opponents():
    roster = {p:SimpleNamespace(team="light" if p=="ball" else "dark")
              for p in ("ball","left","right")}
    prior, last = (65,40,135,110), (51,10,149,130)
    def recover(missing=False, occluded=False, score=.5, separated=False):
        frames = {k:np.full((140,220,3),28,np.uint8) for k in range(6)}
        for f,image in frames.items():
            if f != 3 or not occluded:
                image[68:103,68:132]=205
        tracks = {k:{"left":(8,40,89,110),"right":(110,40,191,110)} for k in frames}
        tracks[0]["ball"] = prior
        if separated:
            tracks[2]['left'] = (0,40,50,110)
            tracks[2]['right'] = (150,40,219,110)
        if missing:
            del tracks[2]["left"]
        proposals = {i:[] for i in frames}
        proposals[0] = [Detection(0,*prior,score)]
        proposals[5] = [Detection(5,*last,.08)]
        flow._recover_contact(tracks,frames,proposals,roster,KITS,0,10.)
        assert all("ball" not in tracks[i] for i in range(1,5))
        return tracks[5].get("ball")
    assert recover() == last
    assert recover(missing=True) is None
    assert recover(separated=True) is None
    assert recover(occluded=True) is None
    assert recover(score=.1) is None
