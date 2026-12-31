"""Fast upload tracking must preserve the camera clock and observation provenance."""
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import field, flow_identity as flow, render
from gridiron_tracking.clips import ClipSpec
from gridiron_tracking.detect import Detection
from gridiron_tracking.registration import vision
from gridiron_tracking.registration.homography import Homography
from gridiron_tracking.registration.lines import FieldLine
from gridiron_tracking.registration.paint_auto import line_offsets, align_hashes
from gridiron_tracking.registration.propagate import PropagatedRegistration


@pytest.mark.parametrize("fps,n",[(59.94,372),(29.97,290),(25.,200),(8.,33)])
def test_sample_clock_uses_original_indices(fps,n):
    indices = list(range(91,91+n))
    sample = render._sample_frames(indices, fps)
    assert len(set(sample)) == len(sample)
    assert sample[0] == 91 and sample[-1] <= indices[-1]
    assert (np.abs(np.array(sample)-91-np.arange(len(sample))*fps/min(10,fps)) <= .501).all()
    if fps==59.94:
        assert len(sample) == 62


def test_mask_only_expansion_and_cache_isolation():
    sparse={7:["first"],10:["second"]}
    assert render._nearest_boxes([7,8,9,10],sparse)=={7:["first"],8:["first"],9:["second"],10:["second"]}
    assert len(sparse)==2
    s=ClipSpec(name="flight",video="example.mp4")
    s.track.identity_mode="sam2"
    old=[s.key(stage) for stage in ("detect","register")]
    s.track.identity_mode="flow"
    assert all(s.key(stage)!=key for stage,key in zip(("detect","register"),old))


def test_missing_paint_lines_preserve_yard_spacing():
    lines=[FieldLine(i,x,x,0,200,400) for i,x in enumerate([64,253,788,967,1157])]
    assert line_offsets(lines,120)==[0,1,4,5,6]


def test_crossfield_scale_requires_two_rows_of_ticks():
    image=np.zeros((540,1200,3),np.uint8)
    h=Homography(np.array([[10.,0,0],[0,-10.,533],[0,0,1.]]))
    for row,y in enumerate(field.NCAA.hashes):
        v=round((53.3-y)*12.)
        for x in range(10,111):
            if x%5:
                image[v-2:v+3,10*x-2:10*x+3]=255
        corrected,evidence=align_hashes(image,h,field.NCAA)
        if row==0:
            assert corrected is h and evidence is None
    assert evidence["scale"] == pytest.approx(1.2,abs=.02)
    assert corrected.to_field([[100,400]])[0,1] == pytest.approx(20,abs=.25)


def test_inside_receivers_are_not_bench_personnel():
    xy=np.array([[20,1],[22,2],[27,3],[30,4],[50,7],[54,8]])
    assert render.broadcast_cuts({0:xy,6:xy},field.NCAA,4)[0]==-4
    crowd=np.vstack([xy,[[i,54.] for i in range(10)]])
    assert render.broadcast_cuts({0:crowd},field.NCAA,4)[1] < 54


def test_paint_residual_follows_panning_camera(monkeypatch):
    reg=PropagatedRegistration(Homography(np.eye(3)))
    for i in range(5):
        reg._H[i]=np.array([[1.,0,i*2],[0,1.,0],[0,0,1.]])
    calls=[]
    def snap(index,h,spec,rounds):
        calls.append(index)
        changed=h.H.copy()
        changed[1,2]=index
        return Homography(changed),4.
    monkeypatch.setattr(vision,"paint_alignment",lambda *args:2.)
    monkeypatch.setattr(vision,"snap_to_paint",snap)
    reg.resnap({i:i for i in range(5)},stride=3)
    assert calls==[0,3,4]
    assert np.allclose(reg.at(2).to_image([[0,0]]),[[4,2]])


def test_motion_never_becomes_observation_and_detections_are_unique(monkeypatch):
    frames={i:np.zeros((80,160,3),np.uint8) for i in (0,3,6,9,12,15)}
    def player(frame,x,score=1):
        return Detection(frame,x,8,x+18,50,score)
    boxes={i:[player(i,20),player(i,90)] for i in frames}
    boxes[6]=[player(6,20),player(6,21,.8)]
    boxes[12]=[]
    teams={"a":SimpleNamespace(team="teamA"),"b":SimpleNamespace(team="teamB")}
    mapper=SimpleNamespace(to_field=lambda f,xy:np.asarray(xy)/10.)
    monkeypatch.setattr(flow,"_flow_boxes",lambda frames,a,b,rects:list(rects))
    tracked,checks=flow.associate(frames,boxes,mapper,teams,3,30,lambda _:None)
    assert tracked[12]=={} and list(tracked[6])==["a"]
    assert set(tracked[0])==set(tracked[15])=={"a","b"}
    assert checks["matches"]==sum(map(len,tracked.values()))-2


def test_gap_repair_requires_single_supported_kit():
    left=(0,0,9,20)
    right=(2,0,11,20)
    middle=(1,0,10,20)
    centers={"light":np.array([220.]),"dark":np.array([20.])}
    def gap(color,extra=False):
        tracked={0:{"p":left},3:{},6:{"p":right}}
        obs={i:[(np.array([1+i/30,2]),b,centers[color],1.)] for i,b in [(0,left),(3,middle),(6,right)]}
        if extra:
            obs[3].append((np.array([1.2,2]),right,centers[color],1.))
        flow._recover_gaps(tracked,obs,["p"],["light"],centers,30)
        return tracked[3]
    assert gap("light")=={"p":middle}
    assert gap("dark")==gap("light",True)=={}
