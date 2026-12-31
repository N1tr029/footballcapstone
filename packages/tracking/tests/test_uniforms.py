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


def test_consistent_diluted_ink_requires_distinct_athletes():
    teams = _teams()
    for torso in teams["a"].values():
        for crop in torso:
            crop[14:26, 12:15] = (119, 116, 192)
    kit = from_crops(teams)[0]
    assert int(kit["trim"][1:3], 16) > 2 * int(kit["trim"][3:5], 16)
    # One reliable chest crop cannot determine the opposite team's accent.
    for key in ("1", "2", "3"):
        for crop in teams["a"][key]:
            crop[14:26, 12:15] = 229
    assert from_crops(teams)[0]["trim"] == "#242A39"


def test_shared_frames_match_video_sampling_without_reopening_the_decoder(monkeypatch, tmp_path):
    from gridiron_tracking import video, uniforms
    teams = _teams()
    row = [players["0"][0] for players in teams.values() for _ in range(4)]
    image = np.concatenate(row, axis=1)
    image.setflags(write=False)
    picks = tuple((str(i), "a" if i < 4 else "b", (i*32, 0, (i+1)*32, 72)) for i in range(8))
    frames = {2: image, 8: image, 14: image}
    monkeypatch.setattr(video, "decoded_frames", lambda path, indices: frames)
    def unexpected(*args):
        raise AssertionError("A cached upload must not be decoded again")
    monkeypatch.setattr(uniforms, "_read_picks", unexpected)
    assert uniforms._sample(str(tmp_path/"game"), 1, 1, tuple((f, picks) for f in frames)) == from_crops(teams)


def test_pad_hints_are_bounded_and_require_repeated_early_boxes():
    boxes = {str(i): {"wide": [0, 0, 104, 100], "thin": [0, 0, 28, 100]}
             for i in range(15)}
    for i in range(8):
        boxes[str(i)]["early"] = [0, 0, 61, 100]
    track = SimpleNamespace(meta={"identity": {"sourceBoxes": boxes, "anchorSourceFrame": 5}})
    assert pad_scales(track) == {"wide": 1.135, "thin": .975}
