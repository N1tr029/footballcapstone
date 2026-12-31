"""Small saved-frame fixtures. No model, clip or desktop service required."""
import pytest

from scripts.audit_tracking_visibility import audit


def track(*boxes):
    return {
        "meta": {
            "clip": {"name": "test"},
            "identity": {"sourceBoxes": {str(i): row for i, row in enumerate(boxes)}},
        },
        "roster": {"a": {"team": "teamA"}, "b": {"team": "teamB"}},
    }


def labels(*frames):
    return {
        "sourceWidth": 100,
        "sourceHeight": 60,
        "frames": {str(i): {"athletes": row} for i, row in enumerate(frames)},
    }


left = [10, 0, 30, 50]
right = [60, 0, 80, 50]
first = {"x": 20, "y": 20, "person": "runner", "team": "teamA"}
second = {"x": 70, "y": 20, "person": "defender", "team": "teamB"}


def test_nested_duplicate_never_earns_two_matches():
    annotation = labels([first, second])
    annotation["frames"]["0"]["unclear"] = [[99, 59]]
    result = audit(track({"a": left, "b": [12, 0, 28, 45]}), annotation)["summary"]
    assert result["matched"] == result["unmatchedTracks"] == 1
    assert result["visible"] == 2 and result["unclear"] == 1
    assert result["matchedVisibleFraction"] == .5
    assert result["matchedFullRosterFraction"] == round(1 / 22, 4)


def test_assignment_prefers_distinct_hits_over_best_individual_cost():
    boxes = {"a": [0, 0, 76, 50], "b": [0, 0, 21, 50]}
    report = audit(track(boxes), labels([first, second]))
    assert report["frames"][0]["trackByPoint"] == ["b", "a"]
    assert report["summary"]["teamConflicts"] == 2


def test_detected_people_are_scored_separately_from_assigned_tracks():
    raw = {"0": [dict(x1=60, x2=80, y1=0, y2=50),
                 dict(x1=10, x2=30, y1=0, y2=50, kind="ball")]}
    report = audit(track({"a": left}), labels([first, second]), raw)
    assert report["frames"][0]["detectorOnly"] == [1]
    assert report["frames"][0]["trackOnly"] == [0]
    assert report["summary"]["detectedVisibleFraction"] == .5


def test_missing_endpoint_counts_separately_from_a_changed_track():
    observed = track({"a": left}, {"a": left}, {}, {"b": left}, {"a": left})
    report = audit(observed, labels(*[[first]] * 5))
    assert [p["result"] for p in report["links"]] == ["same", "missing", "missing", "changed"]
    assert report["summary"]["sameFractionOfPairedLinks"] == .5
    assert report["summary"]["sameFractionOfAllLinks"] == .25


def test_track_can_transfer_to_another_person_despite_missing_link():
    report = audit(track({"a": left}, {"a": right}), labels([first, second], [first, second]))
    assert report["summary"]["missingLinks"] == 2
    assert report["summary"]["sameFractionOfPairedLinks"] is None
    assert report["occupantChanges"] == [
        dict(track="a", start=0, end=1, people=["runner", "defender"])
    ]


def test_empty_frame_is_distinct_from_absent_frame():
    report = audit(track({}), labels([]))
    assert report["summary"]["matchedVisibleFraction"] is None
    with pytest.raises(ValueError, match="not sampled"):
        audit(track({}), labels([], []))


@pytest.mark.parametrize("bad", [
    labels([first, first]), labels([{"x": -1, "y": 0}]),
    dict(labels([]), clip="wrong"), labels(),
])
def test_rejects_bad_annotations(bad):
    with pytest.raises(ValueError):
        audit(track({}), bad)


@pytest.mark.parametrize("invalid", [
    {"absent-from-roster": left}, {"a": [10, 0, 10, 50]},
    {"a": [10, 0, float("nan"), 50]},
])
def test_bad_boxes_or_unknown_people_cannot_earn_coverage(invalid):
    with pytest.raises(ValueError):
        audit(track(invalid), labels([first]))
