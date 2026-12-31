"""Regression checks for whole recordings with no supplied camera boundaries."""
import json
from dataclasses import asdict

import numpy as np
import pytest

from gridiron_tracking import shots


cv2 = pytest.importorskip("cv2")


def scan(monkeypatch, rows, fps=30):
    """Feed the public scanner synthetic frame evidence, retaining real histogram distances."""
    def descriptors(path):
        for i, (angle, turf, grid, blob, motion, details, *extra) in enumerate(rows):
            # A crossfade between two color histograms with no hard cut.
            hist = np.array([np.cos(angle)**2, np.sin(angle)**2], np.float32)
            yield i, hist, turf, .5, motion, grid, blob, grid, blob, details, bool(extra and extra[0])

    monkeypatch.setattr(shots, "_descriptors", descriptors)
    return shots.segment("no-video-required", fps=fps)


def test_elevated_field_between_two_grandstands():
    mask = np.zeros((90, 160), bool)
    mask[42:72, :] = True
    mask[62:68, 10:150:8] = False
    grid, blob = shots.field_region(mask)
    assert grid > .8 and blob < .1
    mask[:60] = False
    grid, blob = shots.field_region(mask)
    assert grid < .5 or blob > .45


def test_camera_dissolve_ends_before_next_play(monkeypatch):
    crowd = (0., .1, .2, .85, .03, 0)
    field = (1.5, .8, .9, .1, .02, 0)
    transition = [(k / 4, .3, .4, .5, .08, 0) for k in range(1, 6)]
    first, second = scan(monkeypatch, [crowd]*120 + transition + [field]*180)
    assert first.end_frame == 124
    assert second.start_frame == 125 and second.end_frame == 304
    assert first.playlike() == 0 and second.playlike() >= .45
    # The upload ledger serializes these offsets as JSON and SQLite integers.
    json.dumps([asdict(first), asdict(second)])


def test_flash_and_sustained_pan_do_not_fragment_a_play():
    distances = np.zeros(180)
    distances[30:32] = .3
    distances[90:150] = .2
    assert not list(shots._dissolves(distances, .35, 30))


def test_recover_sustained_wide_view_before_pan_to_painted_end_zone(monkeypatch):
    field = (.1, .8, .95, .1, .02, 0)
    red = (.1, .2, .2, .8, .02, 0)
    shot, = scan(monkeypatch, [field]*120 + [red]*240)
    assert shot.grid < .55 and shot.blob > .45
    assert shot.playlike() >= .45
    flash, = scan(monkeypatch, [field]*6 + [red]*240)
    assert flash.playlike() == 0


def test_recover_partial_field_with_many_small_features_but_not_one_closeup(monkeypatch):
    mask = np.ones((90, 160), np.uint8)
    mask[:, :80] = 0
    mask[20:24, 5:75:6] = 1
    stats = cv2.connectedComponentsWithStats(mask, 8)[2]
    details = shots._field_details(stats)
    assert details == 12
    partial, = scan(monkeypatch, [(.1, .49, .5, .5, .015, details)]*180)
    closeup, = scan(monkeypatch, [(.1, .49, .5, .5, .015, 1)]*180)
    assert partial.playlike() >= .45 and closeup.playlike() == 0


def test_long_shot_uses_motion_on_field_without_seeking_the_video_again(monkeypatch):
    field = (.1, .8, .95, .1, .006, 0)
    kickoff = (.1, .8, .95, .1, .08, 0)
    crowd = (.1, .1, .2, .85, .2, 0)
    shot, = scan(monkeypatch, [crowd]*90 + [field]*450 + [kickoff]*30 + [field]*360)
    start, stop = shots.play_window("missing-file.mp4", shot)
    assert 300 <= start <= 330
    assert stop - start == 600 and stop <= shot.end_frame + 1


@pytest.mark.parametrize("fps", [10, 30, 60])
def test_uncut_coach_angle_separates_activity_at_motion_valleys(monkeypatch, fps):
    ready = (.1, .81, .95, .1, .001, 14)
    live = (.1, .81, .95, .1, .035, 14)
    rows = [ready] * (75 * fps)
    for start in (10, 36, 60):
        rows[start*fps:(start+6)*fps] = [live] * (6*fps)
    parts = scan(monkeypatch, rows, fps)
    candidates = [p for p in parts if p.playlike() >= .45]
    assert parts[0].start_frame == 0 and parts[-1].end_frame == len(rows)-1
    assert all(a.end_frame+1 == b.start_frame for a, b in zip(parts, parts[1:]))
    assert all(p.seconds <= 20 for p in parts)
    assert len(candidates) == 3
    for start, shot in zip((10, 36, 60), candidates):
        assert shot.start_frame <= start*fps and shot.end_frame+1 >= (start+6)*fps


@pytest.mark.parametrize("grid,blob,motion,detail", [
    (.95, .1, .001, 14), (.95, .1, .03, 0), (.2, .7, .03, 14),
])
def test_uncut_idle_field_blank_grass_or_moving_crowd_stays_rejected(
        monkeypatch, grid, blob, motion, detail):
    frame = (.1, .8, grid, blob, motion, detail)
    camera, = scan(monkeypatch, [frame]*1800)
    assert camera.idle and camera.playlike() == 0


def test_single_foreground_subject_is_not_a_play_but_following_a_runner_is(monkeypatch):
    mask = np.ones((90, 160), bool)
    mask[6:84, 72:91] = False
    assert shots._isolated_foreground(mask)
    mask[:, :22] = False
    assert not shots._isolated_foreground(mask)
    single = (.1, .78, .95, .15, .02, 4, True)
    play = (.1, .78, .95, .08, .02, 6, False)
    close, = scan(monkeypatch, [single]*120)
    zoom, = scan(monkeypatch, [play]*33 + [single]*100)
    assert close.closeup and not close.playlike()
    assert not zoom.closeup and zoom.playlike() >= .45


def test_short_formation_only_qualifies_as_a_whole_moving_recording(monkeypatch):
    formation = (0., .79, .94, .10, .0036, 22)
    short, = scan(monkeypatch, [formation]*144, fps=60)
    assert short.whole_file and short.playlike() >= .45
    for bad in [(0., .79, .94, .10, 0., 22), (0., .79, .94, .10, .0036, 2),
                (0., .79, .75, .30, .0036, 22)]:
        other, = scan(monkeypatch, [bad]*144, fps=60)
        assert other.playlike() < .45
    first, second = scan(monkeypatch, [formation]*144 + [(1.5, .1, .2, .85, .03, 0)]*90, fps=60)
    assert not first.whole_file and first.playlike() < .45 and second.playlike() < .45
