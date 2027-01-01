"""A crossing can reveal the lower legs before the feet are visible again."""
from gridiron_tracking.auto_identity import _hidden_feet

def test_gradual_uncovering_requires_same_blocker_on_both_samples():
    full = (50, 50, 100, 200)
    behind = (50, 50, 100, 165)
    recovering = (50, 61, 100, 182)
    front = (60, 110, 135, 251)
    boxes = {0: {"a":full}, 1: {"a":behind, "b":front},
             2: {"a":recovering,"b":front}, 3: {"a":full}}
    assert _hidden_feet(boxes,10).get("a") == {1,2}
    boxes[2] = {"a":recovering, "c":front}
    assert 2 not in _hidden_feet(boxes,10).get("a",())
    boxes[2] = {"a":(50,75,100,200), "b":front}
    assert 2 not in _hidden_feet(boxes,10).get("a",())
    boxes[1] = {"a":recovering, "b":front}
    boxes[2] = {"a":recovering, "b":front}
    assert not _hidden_feet(boxes,10)
