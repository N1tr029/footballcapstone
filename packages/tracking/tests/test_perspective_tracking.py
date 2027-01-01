"""Guards for camera-dependent box jitter and short occlusions."""

import numpy as np
import pytest

from gridiron_tracking.detect import Detection
from gridiron_tracking.pipeline import _body_evidence
from gridiron_tracking.track import FieldTracker


def test_uncertainty_follows_the_camera_ray_and_ignores_other_box_types():
    class View:
        def to_field(self, frame, pts, height_yards=0.):
            return pts @ np.array([[.04, .0], [-.1, .3]])

    dets = [Detection(0, 10, 20, 26, 60), Detection(0, 5, 5, 12, 12, kind="helmet")]
    errors, tops = _body_evidence(dets, View(), 0)
    np.testing.assert_allclose(errors, [[-.4, 1.2], [0., 0.]])
    assert np.isnan(tops[1]).all()
    assert _body_evidence(dets[1:], View(), 0) is None


def _observe(tracker, frame, points, *, tops=None, team="A", noise=1.35):
    points = np.array(points, float)
    errors = np.tile([0., noise], (len(points), 1))
    tops = points - [0., 10.] if tops is None else np.array(tops, float)
    tracker.update(frame, points, teams=[team]*len(points), body_evidence=(errors, tops))


def _stationary():
    tracker = FieldTracker(dt=1./20.)
    for i in range(6):
        _observe(tracker, i, [[40, 24]])
    return tracker


def test_temporary_occlusion_recovers_same_id_when_top_stays_put():
    tracker = _stationary()
    tracker.update(6, np.empty((0, 2)))
    _observe(tracker, 7, [[40, 27.5]], tops=[[40, 14]])
    _observe(tracker, 8, [[40, 24]])
    assert len(tracker.tracks) == 1
    assert set(tracker.tracks[0].observations) == {*range(6), 7, 8}
    # A top proxy is never recorded as a location.
    assert tracker.tracks[0].observations[7][1] > 23.


@pytest.mark.parametrize("points, tops, team, gaps", [
    ([[43.5, 24]], [[40, 14]], "A", 0),  # sideways, outside the uncertainty axis
    ([[40, 27.5]], [[40, 17.5]], "A", 0),  # entire box moved to a different person
    ([[40, 27.5]], [[40, 14]], "B", 0),  # different kit
    ([[40, 27.5]], [[40, 14]], "A", 2),  # stale prediction
    ([[40, 27.5], [40.15, 27.2]], [[40, 14], [40.15, 14]], "A", 0),  # two continuations
])
def test_doubtful_reappearances_do_not_claim_the_previous_identity(points, tops, team, gaps):
    tracker = _stationary()
    for i in range(gaps):
        tracker.update(6+i, np.empty((0, 2)))
    _observe(tracker, 6+gaps, points, tops=tops, team=team)
    assert tracker.tracks[0].last_seen == 5
    assert len(tracker.tracks) == 1 + len(points)


def test_a_missing_player_cannot_steal_a_neighbours_detection():
    tracker = FieldTracker(dt=1./20.)
    for i in range(6):
        _observe(tracker, i, [[40., 24.], [40., 27.5]])
    _observe(tracker, 6, [[40., 27.5]], tops=[[40., 14.]])
    assert [t.last_seen for t in tracker.tracks] == [5, 6]


def test_noise_floor_preserves_close_view_and_filters_invalid_rows():
    tracker = FieldTracker(dt=1./20., measurement_noise=.35)
    _observe(tracker, 0, [[np.nan, np.nan], [40., 27.5]], noise=.1)
    (player,) = tracker.tracks
    np.testing.assert_allclose(player.P[:2, :2], tracker.R)
    np.testing.assert_allclose(player.top_ray, [40., 17.5])
