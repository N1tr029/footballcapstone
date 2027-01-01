import numpy as np

from gridiron_tracking.ball_motion import Sighting, candidates, link
from gridiron_tracking.registration.homography import Homography


def _point(frame, x, y=20):
    return Sighting(frame, (x * 20, y * 20), (x, y), (0, 0, 20, 12), .8)


def test_isolated_flight_survives_but_static_stains_do_not():
    pool = {i: [_point(i, 30 + i * .7), _point(i, 70)] for i in range(9)}
    flights = link(pool, 30)
    assert len(flights) == 1
    assert len(flights[0]) == 9
    assert flights[0][0].field[0] == 30


def test_short_noise_and_impossible_jumps_cannot_start_a_flight():
    pool = {i: [_point(i, 30 + i * 8)] for i in range(9)}
    assert link(pool, 30) == []
    assert link({i: [_point(i, 30 + i * .7)] for i in range(4)}, 30) == []


def test_jitter_is_not_sustained_motion():
    pool = {i: [_point(i, 30 + (i % 2) * .3)] for i in range(12)}
    assert link(pool, 30) == []


def test_brown_candidates_inside_people_are_excluded():
    import cv2

    image = np.full((1080, 1920, 3), (40, 100, 45), np.uint8)
    cv2.ellipse(image, (900, 450), (11, 7), 0, 0, 360, (30, 55, 85), -1)
    h = Homography(np.array([[30., 0, 0], [0, 30., 0], [0, 0, 1.]]))
    got = candidates(image, [], h, 5)
    assert len(got) == 1
    assert np.linalg.norm(np.array(got[0].pixel) - [900, 450]) < 1
    assert candidates(image, [[870, 410, 930, 510]], h, 5) == []


def test_camera_pan_of_a_fixed_brown_object_is_not_a_flight():
    pool = {i: [Sighting(i, (900 + i*20, 450), (50, 20),
                         (0, 0, 20, 12), .8)] for i in range(12)}
    assert link(pool, 30) == []


def test_a_bad_flight_midpoint_is_removed_before_endpoint_inference():
    pool = {i: [_point(i, 30+i*.7)] for i in range(20)}
    pool[8] = [_point(8, 30+8*.7, 20.8)]
    audit = {}
    flights = link(pool, 30, audit=audit)
    kept = [point for flight in flights for point in flight]
    assert kept and all(p.frame != 8 for p in kept)
    assert all(p.field[1] == 20 for p in kept)
    assert audit["rejectedObservations"][0]["sourceFrame"] == 8


def test_source_video_marker_requires_this_frames_pixel_evidence():
    from gridiron_tracking.verify import draw_ball_sighting

    image = np.zeros((200, 320, 3), np.uint8)
    observations = {5: {"pixel": (160, 100), "field": (40, 20)}}
    assert not draw_ball_sighting(image, 6, observations)
    assert not image.any(), "a missing sighting must not borrow a past ring"
    assert draw_ball_sighting(image, 5, observations)
    assert image.any()


def test_short_dropout_is_time_based_and_never_adds_sightings():
    frames = [0, 2, 4, 8, 10, 12]
    pool = {i: [_point(i, 30 + i * .35)] for i in frames}
    assert [p.frame for p in link(pool, 60)[0]] == frames
    assert not link(pool, 30)


def test_competing_tracks_are_withheld_and_keep_separate_identities():
    from gridiron_tracking.ball_motion import unique_sightings

    audit = {}
    points = unique_sightings([[_point(1, 10), _point(2, 11)],
                               [_point(2, 50), _point(3, 51)]], audit)
    assert set(points) == {1, 3} and audit["ambiguousFrames"] == [2]
    assert points[1]["flightId"] != points[3]["flightId"]


def test_color_fringe_on_a_painted_line_cannot_pass_for_a_ball():
    import cv2

    image = np.full((720, 1280, 3), (40, 100, 45), np.uint8)
    h = Homography(np.diag([20., 20., 1.]))
    # Compression fringe has the right color, area and bounding rectangle,
    # with green surrounding it. The brown component itself is thin.
    for i in range(14):
        image[300+i, 410+i:413+i] = (32, 57, 88)
    cv2.ellipse(image, (770, 320), (8, 5), 35, 0, 360, (32, 57, 88), -1)
    got = candidates(image, [], h, 5)
    assert len(got) == 1 and abs(got[0].pixel[0]-770) < 1


def test_hollow_cluster_lacks_a_filled_ball_center():
    import cv2

    image = np.full((720, 1280, 3), (40, 100, 45), np.uint8)
    cv2.circle(image, (500, 300), 8, (32, 57, 88), 3)
    h = Homography(np.diag([20., 20., 1.]))
    assert not candidates(image, [], h, 5)


def test_silhouette_needs_independent_motion_and_uncovered_pixels():
    from types import SimpleNamespace
    import cv2
    from gridiron_tracking.ball_motion import detect

    maps = {i: Homography(np.array([[20., 0, 2*i], [0, 20., 0], [0, 0, 1.]]))
            for i in range(10)}
    registration = SimpleNamespace(at=maps.get)

    def scan(velocity, covered=False):
        images, boxes = {}, {}
        for i in maps:
            images[i] = np.full((540, 960, 3), (40, 135, 68), np.uint8)
            x = 300 + i*(velocity+2)
            cv2.ellipse(images[i], (x, 225), (4, 3), 0, 0, 360, (20, 47, 26), -1)
            if covered:
                boxes[i] = [[x-10, 210, x+10, 240]]
        return detect(images, boxes, registration, 30)

    assert not scan(0)
    assert not scan(10, covered=True)
    flight, = scan(10)
    assert [p.frame for p in flight] == list(range(1, 10))


def test_snap_transfer_is_estimated_only_when_flight_reaches_passer():
    from gridiron_tracking.auto_pass import apply
    from gridiron_tracking.contract import PlayTrack, RosterEntry, TrackingFrame, PlayerFrame

    players = {"c": PlayerFrame(50, 25), "q": PlayerFrame(45, 25), "r": PlayerFrame(65, 25)}
    frames = [TrackingFrame(t=i/10, players=players, events=[] if i else ["ball_snap"])
              for i in range(16)]
    observations = {str(i): {"flightId": 0, "field": [51-.5*i, 25], "pixel": [140-4*i, 100]}
                    for i in range(3, 10)}
    boxes = {"9": {"q": [90, 80, 115, 135]}}
    track = PlayTrack(roster={p: RosterEntry(p, "A") for p in players}, frames=frames,
                      meta={"fps_in": 30, "clip": {"snap_source_frame": 0},
                            "identity": {"sourceBoxes": boxes},
                            "ball": {"image_observations": observations}})
    hypothesis = {"throwFrame": 24, "catchFrame": 36, "passerId": "q", "receiverId": "r"}
    assert apply(track, hypothesis)[0]
    assert track.meta["automatic_pass"]["estimatedSnapArrivalTime"] == .3
    assert [f.ball.source for f in frames[:4]] == ["carrier", "interpolated", "interpolated", "carrier"]
    assert 50 > frames[1].ball.x > frames[2].ball.x > 45
    assert track.meta["ball"]["measured_fraction"] == 0
    observations["9"]["pixel"] = [400, 100]
    assert apply(track, hypothesis)[0]
    assert "estimatedSnapArrivalTime" not in track.meta["automatic_pass"]


def test_chunked_motion_has_identical_sightings_and_audit_across_boundaries():
    import cv2
    import pytest
    from types import SimpleNamespace
    from gridiron_tracking.ball_motion import detect, measure, finalize

    frames, maps = {}, {}
    for i in range(17):
        frame = np.full((540, 960, 3), (40, 135, 68), np.uint8)
        cv2.ellipse(frame, (300 + i*12, 225), (4, 3), 0, 0, 360, (20, 47, 26), -1)
        frames[i] = frame
        maps[i] = Homography(np.array([[20., 0, 2*i], [0, 20., 0], [0, 0, 1.]]))
    camera = SimpleNamespace(at=maps.get)
    baseline = {}
    flight = detect(frames, {}, camera, 30, baseline)
    assert flight and len(flight[0]) == 16
    for stride in (1, 5, 9):
        parts = []
        for i in range(0, len(frames), stride):
            chunk = {k: frames[k] for k in range(max(0,i-1), min(len(frames), i+stride))}
            parts.append(measure(chunk, {}, camera, start=i))
        audit = {}
        assert finalize(parts, 30, audit) == flight
        assert audit == baseline
        with pytest.raises(ValueError, match="overlapping"):
            finalize(parts + [parts[-1]], 30)


def test_confirmed_arc_recovers_real_burst_and_one_mask_edge_but_never_blockers():
    from gridiron_tracking.ball_motion import _extend

    line = lambda i: _point(i, 50 - .75*i)
    burst = [line(i) for i in (0, 1, 2)]
    flight = [line(i) for i in range(7, 13)]
    rim = {13: [line(13)], 14: [line(14)]}
    joined = _extend(flight, [burst], rim, 30)
    assert [p.frame for p in joined] == [0, 1, 2, 7, 8, 9, 10, 11, 12, 13]
    off_course = [_point(i, 50-.75*i, 25) for i in range(3)]
    assert _extend(flight, [off_course], {13: [_point(13, 40, 22)]}, 30) == flight
    assert _extend(flight, [burst[:2]], {13: [line(13), line(13)]}, 30) == flight


def test_release_uses_only_final_unbroken_run_and_rejects_ambiguous_arcs():
    from gridiron_tracking.ball_motion import _extend

    line = lambda i: _point(i, 50 - .75*i)
    burst = [line(i) for i in (0, 1, 3, 4, 5)]
    flight = [line(i) for i in range(9, 16)]
    assert _extend(flight, [burst], {}, 30) == burst[-3:] + flight
    assert _extend(flight, [burst[:-1]], {}, 30) == flight
    assert _extend(flight, [burst, burst[-3:]], {}, 30) == flight
    bad = [_point(2, 44)] + burst[-3:]
    assert _extend(flight, [bad], {}, 30) == flight


def test_estimated_carrier_bridges_only_short_reachable_holes_and_stops_after_loss():
    from gridiron_tracking.auto_pass import _bound_possession
    from gridiron_tracking.contract import Ball, TrackingFrame

    positions = {0: 50, 3: 51, 4: 51.5, 7: 53, 11: 54}
    frames = [TrackingFrame(t=i/10, players={},
                            ball=Ball(positions[i], 25, source="carrier") if i in positions else None)
              for i in range(12)]
    carriers = {str(i+1): "q" if i < 4 else "r" for i in positions}
    assert _bound_possession(frames, carriers, "r", .4, float("inf")) == .7
    assert all(frames[i].ball.source == "interpolated" for i in (1, 2, 5, 6))
    assert all(frames[i].ball is None for i in range(8, 12))
    assert "12" not in carriers


def test_later_flight_invalidates_receiver_assumption_even_with_continuous_poses():
    from gridiron_tracking.auto_pass import _bound_possession
    from gridiron_tracking.contract import Ball, TrackingFrame

    frames = [TrackingFrame(t=i/10, players={}, ball=Ball(50, 25, source="carrier"))
              for i in range(5)]
    carriers = {str(i+1): "r" for i in range(5)}
    assert _bound_possession(frames, carriers, "r", 0, .2) == .1
    assert list(carriers) == ["1", "2"]


def test_release_may_touch_one_lagging_mask_only_when_uncovered_motion_continues():
    from gridiron_tracking.ball_motion import _extend, _release_bursts

    points = [_point(i, 23+.72*i) for i in range(14)]
    motion = {1: [points[1]], 2: [points[2]]}
    rim = {0: [points[0]]}
    flight = points[7:]
    bursts = _release_bursts(7, motion, rim, 30, set())
    assert _extend(flight, bursts, {}, 30) == points[:3] + flight
    assert not _release_bursts(7, motion, rim, 30, {1})
    assert not _release_bursts(7, {2: motion[2]}, {**rim, 1: motion[1]}, 30, set())
    assert not _release_bursts(7, motion, {0: [_point(0, 50)]}, 30, set())


def test_two_highlight_runs_can_bridge_traffic_without_counting_hidden_pixels():
    from gridiron_tracking.ball_motion import _bridge_highlights

    visible = [*range(6), *range(12, 18)]
    points = {i: [_point(i, 80-.53*i, 15+.015*i*i)] for i in visible}
    joined, = _bridge_highlights(points, 30, set())
    assert [p.frame for p in joined] == visible
    assert not _bridge_highlights(points, 30, {9})
    contradictory = {i: [_point(i, 80-.53*i, 25)] for i in visible if i >= 12}
    assert not _bridge_highlights({**points, **contradictory}, 30, set())


def test_standalone_snap_transfers_then_abstains_at_traffic():
    from gridiron_tracking.auto_pass import apply_snap
    from gridiron_tracking.contract import PlayTrack, RosterEntry, TrackingFrame, PlayerFrame

    roster = {pid: RosterEntry(pid, "A") for pid in ("c", "qb", "rb")}
    frames = [TrackingFrame(t=i/10, players={"c": PlayerFrame(40, 22), "qb": PlayerFrame(45, 22),
                          "rb": PlayerFrame(45, 23 if i >= 6 else 26)},
                          events=[] if i else ["ball_snap"]) for i in range(18)]
    boxes = {"0": {"c": [75, 50, 100, 90]}, "9": {"qb": [140, 45, 170, 100]}}
    track = PlayTrack(roster=roster, frames=frames, meta={"identity": {"sourceBoxes": boxes},
                      "broadcast": {"attacks": "left", "lineOfScrimmage": 40}})
    points = {i: {"flightId": 0, "field": [40+i*.5, 22], "pixel": [95+i*5, 75]}
              for i in range(10)}
    points[20] = {"flightId": 1}
    assert not apply_snap(track, points, 30, 0)
    del points[20]
    boxes["9"]["rb"] = boxes["9"]["qb"]
    assert not apply_snap(track, points, 30, 0)
    del boxes["9"]["rb"]
    assert apply_snap(track, points, 30, 0)
    assert track.meta["automatic_snap"]["recipientId"] == "qb"
    assert track.meta["automatic_snap"]["estimatedRecipientThroughTime"] == .5
    assert frames[1].ball.source == "interpolated"
    assert frames[5].ball.source == "carrier"
    assert all(f.ball is None for f in frames[6:])
    assert track.meta["ball"]["measured_fraction"] == 0
    assert "automatic_pass" not in track.meta
