import pytest

from scripts.build_identity_review import cases_for_play, missed_players


def make_cases(boxes):
    raw = {"meta":{"fps_in":30, "identity":{"sourceBoxes":boxes}}}
    change = {"start":3, "end":9, "track":"p", "people":["runner", "blocker"]}
    play = {"window":[0,12], "outputHashes":{"sourceBoxes":"rev"},
            "identityReview":[change]}
    return list(cases_for_play(raw, play, sha="video", game="Practice", source="film.mp4"))


def test_review_clamps_loop_to_the_play_and_keeps_only_direct_subject_boxes():
    a, b = [1,2,3,4], [2,3,4,5]
    case, = make_cases({"3":{"p":a,"other":b},"6":{"other":b},"9":{"p":b},"12":{"p":a}})
    assert (case["left"],case["right"]) == (0,11)
    assert case["boxes"] == {"3":a,"9":b}
    assert case["key"] == "video/rev/p/3-9"


def test_review_does_not_issue_a_verdict_on_a_missing_endpoint():
    with pytest.raises(ValueError, match="both endpoints"):
        make_cases({"3":{"p":[0,0,4,6]},"9":{}})


def test_misses_separate_shared_detections_from_untracked_and_absent_players():
    raw = {"meta": {"fps_in": 30, "clip": {"name": "fresh"},
                    "identity": {"sourceBoxes": {"3": {"p": [0, 0, 40, 20]}}}},
           "roster": {"p": {}}}
    labels = {"sourceWidth": 120, "sourceHeight": 40, "clip": "original",
              "frames": {"3": {"athletes": [{"x": x, "y": 7} for x in (20, 35, 60, 95)]},
                         "30": {"athletes": [{"x": 45, "y": 5}]}}}
    detections = {"3": [dict(x1=0, y1=0, x2=40, y2=20), dict(x1=50, y1=0, x2=70, y2=20),
                        dict(kind="ball", x1=85, y1=0, x2=100, y2=20)]}
    play = {"window": [1, 30], "outputHashes": {"sourceBoxes": "v1"}}
    cases = list(missed_players(raw, play, labels, detections, game="Practice", sha="abc", source="film.mp4"))
    assert [c["reason"] for c in cases] == ["Shared box only", "Box found, no track", "No box"]
    assert [c["point"]["x"] for c in cases] == [35, 60, 95]
    assert len({c["key"] for c in cases}) == 3
    assert all(c["left"] == 1 and c["right"] < 30 and c["start"] == 3 for c in cases)
    assert labels["clip"] == "original"
