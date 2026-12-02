"""Future evidence corrects past ball guesses without manufacturing sightings."""
from copy import deepcopy

import numpy as np
import pytest

from gridiron_tracking.ball import BallSample, reconcile, revise_play, track_ball
from gridiron_tracking.contract import Ball, PlayTrack, TrackingFrame


def samples(n=9, source="detected", speed=18.):
    return [BallSample(i/10, 40+speed*i/10, 20, source, .7) for i in range(n)]


def test_future_sequence_overturns_the_first_high_confidence_detection():
    times = [i/10 for i in range(9)]
    candidates = {s.t: [(s.x, s.y, .5)] for s in samples()}
    candidates[0] = [(20, 45, .99), (40, 20, .2)]
    out = track_ball(times, candidates)
    assert out.samples[0].x == 40
    assert all(s.measured for s in out.samples)
    assert out.consistency["rejectedObservations"][0]["x"] == 20


def test_later_evidence_removes_a_wrong_midpoint_even_below_the_speed_limit():
    evidence = samples()
    evidence[4] = BallSample(.4, evidence[4].x, 21.5, "detected", .99)
    out = reconcile([s.t for s in evidence], evidence)
    assert out.samples[4].source == "interpolated"
    assert [out.samples[4].x, out.samples[4].y] == pytest.approx([47.2, 20])
    rejected = out.consistency["rejectedObservations"]
    assert any(s["t"] == .4 and s["reason"] == "contradicted_by_surrounding_motion" for s in rejected)
    assert evidence[4].y == 21.5, "raw evidence must not be silently rewritten"


def test_false_carrier_hop_is_repaired_using_past_and_future_positions():
    evidence = samples(source="carrier", speed=5.)
    evidence[4] = BallSample(.4, 65, 35, "carrier", .99)
    out = reconcile([s.t for s in evidence], evidence)
    assert out.samples[4].source == "interpolated" and not out.samples[4].measured
    assert [out.samples[4].x, out.samples[4].y] == pytest.approx([42, 20])
    assert max(np.hypot(b.x-a.x, b.y-a.y) for a, b in zip(out.samples, out.samples[1:])) < 1


def test_a_correct_alternative_can_replace_the_rejected_midpoint():
    evidence = samples()
    evidence.append(BallSample(.4, evidence[4].x, 21.5, "detected", .99))
    out = reconcile([i/10 for i in range(9)], evidence)
    assert out.samples[4].source == "detected"
    assert out.samples[4].y == 20
    assert out.samples[4].confidence == .7


def test_fast_throw_and_sustained_direction_change_are_not_flattened():
    evidence = samples(speed=28.)
    out = reconcile([s.t for s in evidence], evidence)
    assert all(s.measured for s in out.samples)
    turning = [BallSample(i/10, 40+min(i, 4)*2, 20+max(i-4, 0)*2, "detected", .8) for i in range(9)]
    out = reconcile([s.t for s in turning], turning)
    assert all(s.measured for s in out.samples)
    assert [(s.x, s.y) for s in out.samples] == [(s.x, s.y) for s in turning]


def test_missing_pass_evidence_does_not_become_an_invented_flight():
    evidence = [BallSample(0, 40, 20, "carrier", .8), BallSample(.1, 40.5, 20, "carrier", .8),
                BallSample(.7, 55, 20, "carrier", .8), BallSample(.8, 55.5, 20, "carrier", .8)]
    out = reconcile([i/10 for i in range(9)], evidence)
    assert all(s.source == "none" for s in out.samples[2:7])
    assert out.samples[-1].source == "carrier"


def test_a_long_unknown_gap_is_not_interpolated_and_a_single_guess_is_unconfirmed():
    evidence = [BallSample(0, 40, 20, "detected", .8), BallSample(.1, 42, 20, "detected", .8),
                BallSample(2, 80, 20, "detected", .8), BallSample(2.1, 82, 20, "detected", .8)]
    out = reconcile([i/10 for i in range(22)], evidence, extrapolate=False)
    assert all(s.source == "none" for s in out.samples[2:20])
    assert reconcile([0], evidence[:1]).samples[0].source == "none"


def test_saved_tracks_are_revised_once_and_preserve_rejected_evidence():
    evidence = samples(source="carrier", speed=5.)
    evidence[4] = BallSample(.4, 65, 35, "carrier", .99)
    track = PlayTrack(frames=[TrackingFrame(t=s.t, players={}, ball=Ball(s.x, s.y, source=s.source)) for s in evidence])
    revise_play(track)
    assert track.frames[4].ball.source == "interpolated" and track.frames[4].ball.x == 42
    assert track.meta["ball"]["consistency"]["originalPositions"][4]["x"] == 65
    first = deepcopy(track.to_json())
    revise_play(track)
    assert track.to_json() == first


def test_invalid_coordinates_and_timestamps_cannot_publish_bad_json():
    evidence = samples()
    evidence.append(BallSample(.4, float("nan"), 20, "detected", .9))
    out = reconcile([i/10 for i in range(9)], evidence)
    assert out.consistency["invalidObservations"] == 1
    assert all(np.isfinite([s.x, s.y]).all() for s in out.samples)
    with pytest.raises(ValueError, match="strictly increasing"):
        reconcile([0, 0], evidence)
