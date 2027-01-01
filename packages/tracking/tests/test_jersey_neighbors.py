"""Only a stable, unobscured jersey may be borrowed across unsampled frames."""
import numpy as np
import pytest
from gridiron_tracking import jerseys

cv2 = pytest.importorskip("cv2")


def test_torso_matching_respects_ticks_and_overlay(monkeypatch):
    ref = np.random.default_rng(197).integers(0,256,(320,350,3),dtype=np.uint8)
    frames = {k: np.roll(ref,k-4,axis=1) for k in range(9)}
    box = (122,70,222,270)
    def panel(torso,h):
        assert h == 200
        assert np.array_equal(torso,ref[78:182,122:222])
        return 17,torso[:,:,1]
    monkeypatch.setattr(jerseys,"_number_panel",panel)
    def reads(ticks=(1,4,7),band=False):
        bands = np.zeros(90,bool)
        if band:
            bands[32:39] = True
        return [f for f,_ in jerseys._adjacent_ink(4,box,frames,ticks,bands,30)]
    assert reads() == [3,2,5,6]
    assert reads([3,4,6]) == [5]
    assert reads(band=True) == []
    frames[3] = np.zeros_like(ref)
    assert reads() == [5,6]
    del frames[5]
    assert reads() == []


def test_duplicate_and_inconsistent_votes_have_no_consensus():
    reads = [{"number":68,"confidence":.68,"frame":f} for f in (5,6,6)]
    assert jerseys.consensus(reads) is None
    reads.append({"number":68,"confidence":.68,"frame":4})
    assert jerseys.consensus(reads)["frames"] == 3
    reads.append({"number":66,"confidence":.82,"frame":7})
    assert jerseys.consensus(reads) is None
