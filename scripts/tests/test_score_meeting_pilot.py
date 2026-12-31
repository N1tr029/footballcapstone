import pytest

from scripts.score_meeting_pilot import score


def sample():
    return [dict(coach="c", rep=str(i), tool="current" if i<5 else "hindsight",
                 seconds=seconds, unseen="yes", clip_kept="yes", tags_kept="yes",
                 notes_kept="yes", reopened_offline="yes")
            for i, seconds in enumerate([20, 20, 15, 20, 45, 15, 10, 15, 15, 120])]


def test_five_moment_threshold_uses_median_and_records_losses():
    rows = sample()
    result = score(rows)["c"]
    assert result["percentSaved"] == 25 and result["prepAndRecoveryTargetMet"]
    rows[6]["notes_kept"] = "no"
    assert not score(rows)["c"]["prepAndRecoveryTargetMet"]
    assert score(rows)["c"]["issues"] == [{"rep": "6", "check": "notes_kept"}]


@pytest.mark.parametrize("change", [dict(rep="0"), dict(seconds="nan"), dict(reopened_offline="")])
def test_missing_or_repeated_evidence_is_not_a_pass(change):
    rows = sample()
    rows[-1].update(change)
    with pytest.raises(ValueError):
        score(rows)
    with pytest.raises(ValueError):
        score(rows[:-1])
