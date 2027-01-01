"""An identity swap requires two independently tracked heads across a merger."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import flow_identity as flow


def _crossing(*, swapped=True):
    # The detector samples alternate source frames. The two textured heads
    # pass in opposite directions at different depths, staying fully visible.
    rng = np.random.default_rng(7)
    patches = rng.integers(30, 245, size=(2, 40, 36, 3), dtype=np.uint8)
    frames, tracked = {}, {}
    for f in range(29):
        a, b = 16 + 4*f, 128 - 4*f
        image = np.full((190, 180, 3), 20, dtype=np.uint8)
        image[20:60, a:a+36] = patches[0]
        image[70:110, b:b+36] = patches[1]
        frames[f] = image
        if f % 2:
            continue
        first, second = (a, 20, a+36, 120), (b, 70, b+36, 170)
        if 8 < f < 20:
            tracked[f] = {"b": (min(a, b), 20, max(a, b)+36, 170)}
        elif swapped and f >= 20:
            tracked[f] = {"a": second, "b": first}
        else:
            tracked[f] = {"a": first, "b": second}
    roster = {p: SimpleNamespace(team="teamA") for p in ("a", "b")}
    return tracked, frames, roster


def _abstains(tracked, frames, roster):
    before = deepcopy(tracked)
    assert flow._merged_teammates(tracked, frames, roster, anchor=0, fps=20) is None
    assert tracked == before


@pytest.mark.parametrize("last_box_excludes_second", [False, True])
def test_supported_crossing_permutes_only_existing_detections(last_box_excludes_second):
    pytest.importorskip("cv2")
    tracked, frames, roster = _crossing()
    if last_box_excludes_second:
        roster["a"].team = roster["b"].team = "teamB"
        tracked[18]["b"] = (88, 20, 124, 120)
    before = deepcopy(tracked)
    seam = 18 if last_box_excludes_second else 20
    evidence = flow._merged_teammates(tracked, frames, roster, anchor=0, fps=20)
    assert evidence and evidence["seam"] == seam
    assert set(tracked) == set(before)
    for f, row in before.items():
        expected = row if f < seam else {("b" if p == "a" else "a"): box for p, box in row.items()}
        assert tracked[f] == expected
    _abstains(tracked, frames, roster)


def test_already_correct_crossing_stays_correct():
    pytest.importorskip("cv2")
    _abstains(*_crossing(swapped=False))


@pytest.mark.parametrize("case", ["missing", "blank", "lazy"])
def test_absent_or_unusable_image_evidence_cannot_swap(case):
    pytest.importorskip("cv2")
    tracked, frames, roster = _crossing()
    if case == "missing":
        del frames[13]  # Source frame between two detection ticks.
    elif case == "blank":
        for image in frames.values():
            image.fill(0)
    else:
        class Lazy(dict):
            cache = {}

            def __getitem__(self, index):
                pytest.fail("Crossing validation must not seek a lazy decoder")

        frames = Lazy(frames)
    _abstains(tracked, frames, roster)


@pytest.mark.parametrize("teams", [("teamA", "teamB"), ("unknown", "unknown"), (None, None)])
def test_rejects_unknown_or_different_teams_before_flow(monkeypatch, teams):
    tracked, frames, roster = _crossing()
    roster["a"].team, roster["b"].team = teams
    monkeypatch.setattr(flow, "_pair_bridge", lambda *_: pytest.fail("Ineligible teams"))
    _abstains(tracked, frames, roster)


def test_two_possible_partners_abstain_before_flow(monkeypatch):
    tracked, frames, roster = _crossing()
    roster["third"] = SimpleNamespace(team="teamA")
    for row in tracked.values():
        left, top, right, base = row["b"]
        row["third"] = (left+3, top, right+3, base)
    monkeypatch.setattr(flow, "_pair_bridge", lambda *_: pytest.fail("Ambiguous crossing"))
    _abstains(tracked, frames, roster)
