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
