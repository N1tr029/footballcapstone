"""Anonymous displacement model, independent from pass-review features."""

import json
import math

import numpy as np
import pytest

import train_motion as train
from gridiron_counterfactual.motion import RADIUS_YARDS, project


def test_predicts_displacement_in_yards_without_attached_identity():
    assert project([(48, 22)] * 9) == (0, 0)
    dx, dy = project([(48 + i * .6, 22) for i in range(9)])
    assert 2.5 < dx < 3.2 and dy == 0
    assert RADIUS_YARDS > 0


@pytest.mark.parametrize("reflection", [-1, 1])
def test_rotation_translation_and_mirror(reflection):
    points = np.array([(i / 2, i**2 / 40) for i in range(9)])
    c, s = math.cos(.713), math.sin(.713)
    matrix = np.array([[c, -s], [s * reflection, c * reflection]])
    transformed = points @ matrix + [26, 18]
    assert project(transformed) == pytest.approx(np.array(project(points)) @ matrix, abs=1e-11)


@pytest.mark.parametrize("history", [
    None, [], [(0, 0)] * 8, [(0, 0)] * 10, [(0,)] * 9, [(1, 2, 3)] * 9,
    [(0, 0)] * 8 + [None], [(True, 1)] * 9, [("5", 0)] * 9,
    [(0, float("nan"))] * 9, [(float("inf"), 0)] * 9,
])
def test_requires_exactly_nine_finite_points(history):
    with pytest.raises(ValueError):
        project(history)


@pytest.mark.parametrize("invalid", [
    {"gameId": 999000001}, {"source": "vision"}, {"simulated": True},
    {"simulatedFrom": 301}, {"simulationStartFrameId": 25}, {"frameRate": 30},
    {"provenance": {"coordinates": {"source": "vision", "measured": False}}},
    {"provenance": {"coordinates": {"source": "simulated", "simulated": True}}},
    {"provenance": {"coordinates": {"source": "ngs", "measured": False}}},
])
def test_no_synthetic_or_vision_training_examples(invalid):
    play = dict(gameId=train.GAME_ID, frameRate=10, schemaVersion=1)
    assert train.observed(play)
    assert not train.observed({**play, **invalid})


@pytest.mark.parametrize("seed", [None, 123])
def test_future_changes_only_the_target(seed):
    # One 14-frame window per player. The final sample index is 13, and
    # indices 9 through 12 cannot influence the eight input differences.
    xy = np.arange(14 * 22 * 2, dtype=float).reshape(14, 22, 2)

    def examples():
        return train.examples(xy, None if seed is None else np.random.default_rng(seed))

    history, target = examples()
    assert history.shape == (22, 9, 2)
    np.testing.assert_allclose(history[:, -1] + target, xy[13])
    xy[9:13] += 999
    xy[13] -= 3
    changed, changed_target = examples()
    np.testing.assert_array_equal(history, changed)
    np.testing.assert_allclose(changed_target, target - 3)


def test_pure_python_inference_matches_training_features():
    rng = np.random.default_rng(127)
    histories = rng.normal(size=(200, 9, 2)).cumsum(axis=1)
    histories *= np.linspace(.01, 2, len(histories))[:, None, None]
    model = json.loads(train.OUTPUT.read_text(encoding="utf-8"))
    fitted = np.einsum("n,bnd->bd", model["weights"], train.features(histories))
    np.testing.assert_allclose([project(h) for h in histories], fitted, atol=1e-12)


def test_reproduce_committed_play_split_fit_and_endpoint_errors():
    if not (train.PLAYS / "index.json").exists():
        pytest.skip("Bundled game not installed")
    plays = train.load_plays()
    fit, held = train.split(plays)
    assert len(fit) == 92 and len(held) == 23
    assert not (set(fit) & set(held))
    assert sorted(fit + held) == sorted(plays)
    assert train.split(dict(reversed(list(plays.items())))) == (fit, held)
    saved = json.loads(train.OUTPUT.read_text(encoding="utf-8"))
    assert saved["held_out_play_ids"] == [key[1] for key in held]
    rebuilt = train.build(plays)
    assert rebuilt["train_windows"] == saved["train_windows"] == 90068
    assert rebuilt["test_windows"] == saved["test_windows"] == 18876
    np.testing.assert_allclose(rebuilt["weights"], saved["weights"], atol=1e-10)
    for condition in ("clean", "noisy"):
        report = rebuilt[condition]
        assert report["mean_error_yards"] == pytest.approx(saved[condition]["mean_error_yards"])
        assert report["model_p80_yards"] == pytest.approx(saved[condition]["model_p80_yards"])
        assert report["wins_over_cv_0.5s"] == saved[condition]["wins_over_cv_0.5s"]
    scores = rebuilt["noisy"]["mean_error_yards"]
    assert all(scores["model"] < scores[k] for k in scores if k != "model")
    assert rebuilt["noisy"]["model_p80_yards"] == pytest.approx(RADIUS_YARDS)
