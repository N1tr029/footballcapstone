"""Use separate proposals for overlapping opponents only with two-sided support."""
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import flow_identity as flow
from gridiron_tracking.detect import Detection


@pytest.mark.parametrize("failure", [None, "same kit", "no return", "wrong yard", "ambiguous", "merged only"])
def test_split_requires_two_distinct_opponents_and_motion_evidence(monkeypatch, failure):
    rear, front = (20, 10, 60, 75), (20, 45, 60, 110)
    merged = (20, 10, 60, 110)
    light, dark = np.full(5, 180.), np.full(5, 60.)
    frames = {f: None for f in (0, 5, 10)}
    teams = {"a": "white", "b": "blue"}
    tracked = {0: {"a": rear, "b": front}, 5: {"a": merged}, 10: {"a": rear, "b": front}}
    if failure == "no return":
        del tracked[10]["b"]
    if failure == "wrong yard":
        tracked[10]["b"] = (75, 45, 115, 110)
    if failure == "ambiguous":
        teams["c"] = "blue"
        for f in [0, 10]:
            tracked[f]["c"] = (16, 47, 56, 112)
    boxes = {f: [Detection(f, *b, .8) for b in tracked[f].values()] for f in frames}
    if failure != "merged only":
        boxes[5] += [Detection(5, *rear, .15), Detection(5, *front, .4)]
    monkeypatch.setattr(flow, "kit_color", lambda image, d: light if d.y1 < 20 or failure == "same kit" else dark)
    reg = SimpleNamespace(to_field=lambda frame, xy: np.array(xy)/15.)
    results = flow._separate_crossings(tracked, frames, boxes, reg, teams,
                                       {"white": light, "blue": dark}, 10.)
    if failure:
        assert not results and tracked[5] == {"a": merged}
    else:
        assert results == [dict(frame=5, rear="a", front="b", before=0, after=10)]
        assert tracked[5] == {"a": rear, "b": front}
