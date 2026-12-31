"""Replay appearance can change independently of the position and identity data."""
from types import SimpleNamespace

import numpy as np

from gridiron_tracking.uniforms import estimate, from_crops, pad_scales


def _crops(jersey, head, pants, stripe):
    # OpenCV channel order, normalized to the sampler's crop dimensions.
    image = np.full((72, 32, 3), jersey, np.uint8)
    image[:12] = head
    image[31:44] = pants
    image[14:26, 12:15] = stripe
    return {str(n): [image] * 4 for n in range(4)}


def _teams():
    white, navy = (230, 230, 230), (55, 28, 22)
    gold, red = (95, 165, 215), (35, 40, 208)
    return {"a": _crops(white, gold, gold, red), "b": _crops(navy, navy, white, white)}


def test_kit_pieces_are_independent_and_balance_athletes():
    teams = _teams()
    teams["a"]["0"] = teams["b"]["0"] * 100
    a, b = from_crops(teams)
    assert a["sampledPlayers"] == 4
    assert a["jersey"] == "#F1F1EE"
    assert a["helmet"] == "#D3A669" and a["pants"] == "#CFA264"
    assert int(a["trim"][1:3], 16) > 130
    assert b["jersey"] == b["helmet"] != b["pants"]
    assert int(b["jersey"][1:3], 16) < 50


def test_ambiguous_or_sparse_samples_use_defaults_for_both_teams():
    teams = _teams()
    assert from_crops({"a": teams["a"], "b": teams["a"]}) == []
    del teams["a"]["1"], teams["a"]["2"]
    assert from_crops(teams) == []
    assert from_crops({"b": teams["b"]}) == []


def test_missing_boxes_do_not_open_video(tmp_path):
    assert estimate(SimpleNamespace(meta={}), tmp_path / "missing.mp4") == []


def test_pad_hints_are_bounded_and_require_repeated_early_boxes():
    boxes = {str(i): {"wide": [0, 0, 104, 100], "thin": [0, 0, 28, 100]}
             for i in range(15)}
    for i in range(8):
        boxes[str(i)]["early"] = [0, 0, 61, 100]
    track = SimpleNamespace(meta={"identity": {"sourceBoxes": boxes, "anchorSourceFrame": 5}})
    assert pad_scales(track) == {"wide": 1.135, "thin": .975}
