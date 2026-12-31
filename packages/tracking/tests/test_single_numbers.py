"""Exercise the isolated-digit fallback without invoking the OS OCR worker."""
from types import SimpleNamespace

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
from gridiron_tracking import jerseys, single_numbers


def _shirt(pattern=("11111", "11000", "11000", "11111", "11011", "11011", "11111")):
    bits = np.array([list(map(int,row)) for row in pattern],np.uint8)
    ink = cv2.resize(bits*200,(22,35),interpolation=cv2.INTER_NEAREST)
    body = np.full((104,120,3),22,np.uint8)
    body[35:70,49:71] += ink[:,:,None]
    return body


def test_standalone_digit_requires_distinct_frames_and_intact_flanks():
    torso = _shirt()
    views = [(i,torso,200) for i in (0,3,6,9)]
    assert [r["number"] for r in single_numbers.observations(views)] == [6]*4
    assert not single_numbers.observations(views[:3]*3)
    assert not single_numbers.observations([(i,torso[:,49:],200) for i in range(6)])
    torso[35:70,74:96] = torso[35:70,49:71]
    assert not single_numbers.observations(views)


def test_two_distinct_numbers_do_not_combine():
    first = _shirt()
    other = _shirt(("11111","00011","00011","00110","00110","01100","01100"))
    views = [(f,first if f<4 else other,200) for f in range(8)]
    assert not single_numbers.observations(views)


@pytest.mark.parametrize("partial", [True, False])
def test_single_number_never_overrides_an_unconfirmed_native_read(monkeypatch,partial):
    body = _shirt()
    frames = {i:np.full((220,160,3),22,np.uint8) for i in (0,10,20,30,40,50)}
    for image in frames.values():
        image[8:112,20:140] = body
    boxes = {i:{"p":[20,0,140,200]} for i in frames}
    responses = [[{"number":26,"confidence":.96}]] if partial else []
    monkeypatch.setattr(jerseys,"read_crop",lambda *_: responses.pop() if responses else [])
    track = SimpleNamespace(meta={}, roster={"p":SimpleNamespace(team="A")})
    accepted = jerseys._annotate(track,frames,boxes,30,8,object(),lambda _:None)
    if partial:
        assert not accepted
    else:
        assert accepted["p"]["number"] == 6
        assert all(r["source"]=="isolated block digit"
                   for r in track.meta["jerseys"]["observations"]["p"])
