"""Detector ownership and replay-only uniform evidence through occlusion."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import flow_identity as flow
from gridiron_tracking.detect import Detection
from gridiron_tracking.replay_stability import _contact_estimates, stabilize_document


LIGHT = np.array([202.,128.,128.,256.,256.])
DARK = np.array([42.,128.,128.,256.,256.])
KITS = {"a":LIGHT, "b":DARK}


def test_two_crops_return_after_a_same_team_crossing(monkeypatch):
    frames = {f:np.zeros((145,200,3),np.uint8) for f in range(5)}
    teams = {"passer":"a", "runner":"a"}
    merged, near, far = (62,20,138,120), (92,20,136,120), (63,20,108,119)
    def fit(*, alternative=True, ambiguous=False, swap=True, rival=False):
        tracked = {
            0:{"passer":(50,20,90,120),"runner":(110,20,150,120)},
            1:{"passer":merged}, 2:{"passer":merged},
            3:{"passer":merged,"runner":near},
            4:{"passer":(110,20,150,120),"runner":(50,20,90,120)}
        }
        if not swap:
            tracked[4] = dict(tracked[0])
        boxes = {f:[Detection(f,*b,.85) for b in people.values()] for f,people in tracked.items()}
        if alternative:
            boxes[3].append(Detection(3,*far,.42))
        if ambiguous:
            boxes[3].append(Detection(3,61,20,103,115,.4))
        monkeypatch.setattr(flow,"kit_color",lambda image,d: DARK if rival and d.x1 == 63 else LIGHT)
        report = flow._split_teammates(tracked,frames,boxes,teams,KITS,10,0)
        assert tracked[1] == tracked[2] == {"passer":merged}
        if report:
            assert tracked[3] == {"passer":near,"runner":far}
            assert report[0]["before"]==0 and report[0]["after"]==4
        return report
    assert fit()
    assert not fit(alternative=False)
    assert not fit(ambiguous=True)
    assert not fit(swap=False)
    assert not fit(rival=True)


def test_one_more_torso_needs_two_opponents_and_an_independent_anchor(monkeypatch):
    monkeypatch.setattr(flow, "kit_color", lambda im,d: LIGHT)
    roster = {p:SimpleNamespace(team=t) for p,t in {"carrier":"a","a":"b","b":"b"}.items()}
    frames = {f:np.full((130,200,3),40,np.uint8) for f in range(2)}
    for image in frames.values():
        image[40:76,78:124] = 215
    torso = (68,24,133,91)
    def recover(*, score=.75, two=True):
        tracked = {0:{"carrier":torso}, 1:{"a":(43,22,83,89),"b":(117,30,187,92)}}
        if not two:
            tracked[1]["b"] = (150,30,198,92)
        proposals = {0:[Detection(0,*torso,score)], 1:[Detection(1,*torso,.07)]}
        matches = flow._recover_contact(tracked,frames,proposals,roster,KITS,0,10.)
        if matches:
            assert tracked[1]["carrier"] == torso
        return matches
    assert recover()
    assert not recover(score=.1)
    assert not recover(two=False)


def test_estimated_uniform_path_needs_an_unbroken_patch_and_both_anchors():
    reg = SimpleNamespace(to_field=lambda f,xy:np.asarray(xy)/25)
    roster = {p:SimpleNamespace(team=t) for p,t in {"player":"a","rival":"b","other":"a"}.items()}
    frames = {f:np.full((180,225,3),40,np.uint8) for f in range(7)}
    tracked = {f:{"rival":(48,35,96,127)} for f in frames}
    for f,image in frames.items():
        move = 4*min(f,6-f)
        image[58:107,90+move:130+move] = 214
    tracked[0]["player"] = tracked[6]["player"] = (75,41,145,125)
    original = deepcopy(tracked)
    paths = flow._contact_paths(tracked,frames,roster,KITS,reg,10.)
    assert len(paths)==1 and len(paths[0]["offsets"])==5
    assert paths[0]["offsets"][2][1] > .12
    assert tracked == original
    tracked[3]["other"] = (78,38,149,142)
    assert not flow._contact_paths(tracked,frames,roster,KITS,reg,10.)
    del tracked[3]["other"]
    frames[2].fill(40)
    assert not flow._contact_paths(tracked,frames,roster,KITS,reg,10.)
    frames[2] = frames[4]
    outlier = SimpleNamespace(to_field=lambda f,xy: np.asarray(xy)/25 + f)
    assert not flow._contact_paths(tracked,frames,roster,KITS,outlier,10.)
    del tracked[6]["player"]
    assert not flow._contact_paths(tracked,frames,roster,KITS,reg,10.)


@pytest.mark.parametrize("mirrored", [True, False])
def test_path_guidance_preserves_all_measured_rows_and_gap_provenance(mirrored):
    document = {"frameRate":10,"snapFrameId":2,
                "players":[{"nflId":5,"trackId":"runner","club":"A","side":"offense"}],
                "frames":[{"frameId":i+1,"players":[{"nflId":5,"x":40.,"y":21.,"o":0.,"dir":0.,"s":0.}]
                           if i in (0,5) else []} for i in range(6)],
                "provenance":{"mirrored":mirrored,"identity":{"observationChecks":{
                    "contactClock":{"fps":30.,"snap":93},
                    "contactPaths":[{"playerId":"runner","start":90,"stop":105,
                                     "offsets":[[f,.26,-.11] for f in (93,96,99,102)]}]}}}}
    original = deepcopy(document)
    shown = stabilize_document(document)
    assert document == original
    assert shown["provenance"]["replayStability"]["contactEstimates"] == 4
    for i,frame in enumerate(shown["frames"]):
        row = frame["players"][0]
        if i in (0,5):
            assert row["observed"] and row["observation"] == original["frames"][i]["players"][0]
        else:
            assert row["trackingStatus"] == "interpolated" and not row["observed"]
            assert "observation" not in row
            assert row["x"] == pytest.approx(39.74 if mirrored else 40.26)
    illustrated = stabilize_document({**document, "simulated":True})
    assert "contactEstimates" not in illustrated["provenance"]["replayStability"]
    checks = original["provenance"]["identity"]["observationChecks"]
    path = np.zeros((6,2))
    assert not _contact_estimates(path,[0,2,5],"runner",checks,1,10,mirrored)
    assert not _contact_estimates(path,[0,5],"runner",checks,2,10,mirrored)
    checks["contactPaths"][0]["offsets"][0][1] = 3.
    assert not _contact_estimates(path,[0,5],"runner",checks,1,10,mirrored)
    assert not path.any()
