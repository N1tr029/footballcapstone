import pytest

from scripts.audit_replay_evidence import summarize_track


def test_replay_estimates_do_not_become_observations():
    meta = {
        "clip": {"start_frame": 0, "stop_frame": 3},
        "identity": {
            "sourceBoxes": {"0": {"a": []}, "2": {"b": []}},
            "observationChecks": {"contactPaths": [{"playerId": "a", "offsets": [[1, .1, .1]]}]},
        },
        "snap_estimate": {"frame": 0},
        "ball": {"image_observations": {"0": {"pixel": [55, 10]}, "1": {"source": "carrier"}}},
    }
    raw = {"meta": meta, "frames": [
        {"players": {"a": {}, "b": {"observed": False}}},
        {"players": {"a": {"estimated": True}}},
    ]}
    plan = {"start": 0, "stop": 3, "maps": {"0": [[1]], "1": [[1]], "2": None}}
    row = summarize_track(raw, plan)
    assert row["mappedFrames"] == 2 and row["sourceFrames"] == 3
    assert row["snapEstimate"] == 0 and row["visibleBallFrames"] == 1
    assert row["contactGuidePoints"] == 1 and row["detectorBoxesOnMappedFrames"] == 1
    assert row["emptyReplaySamples"] == 1 and row["medianObservedPlayers"] == .5
    meta["snap_estimate"] = {"frame": None}
    assert summarize_track(raw, plan)["snapEstimate"] is None
    plan["maps"]["3"] = [[1]]
    with pytest.raises(ValueError, match="outside source window"):
        summarize_track(raw, plan)


def test_original_frames_are_counted_once_even_when_the_scanner_recuts_a_shot():
    from scripts.audit_replay_evidence import coverage_gaps

    def shot(i, a, b, state):
        return dict(ordinal=i, start=a, stop=b, state=state, fps=30)

    metadata = dict(id="film", view="broadcast", game="A", sha256="abc")
    base = dict(metadata, shots=[shot(1, 0, 30, "film")])
    run = dict(metadata, shots=[shot(1, 5, 10, "film"), shot(2, 10, 35, "ready")])
    facts = coverage_gaps(base, run, set(range(15, 35)))
    assert facts == dict(fps=30, originalFrames=30, mapped=15, outsideCurrentCuts=5,
                         filmOnly=5, withinPartialReplays=5)
    with pytest.raises(ValueError, match="outside"):
        coverage_gaps(base, run, {1, 10})
