"""Association checks independent of the two broadcast development clips."""
from types import SimpleNamespace

import numpy as np

from gridiron_tracking import flow_identity as flow
from gridiron_tracking.auto_pass import _snap_alignment
from gridiron_tracking.detect import Detection


def test_weak_and_edge_seeds_need_two_other_source_frames():
    point = np.array([30., 10.])

    def sample(frame):
        return [(Detection(frame, 10, 10, 22, 48, .2), point),
                (Detection(frame, 60, 50, 77, 80, .8), point)]

    pairs = {0: sample(0), 3: sample(3), 6: sample(6), 30: sample(30)}
    pairs[0].append((Detection(0, 100, 10, 125, 50, .18), point))
    pairs[30].append((Detection(30, 100, 10, 125, 50, .9), point))
    supported = flow._supported_formation(pairs, 30., 80)
    assert [len(supported[f]) for f in (0, 3, 6, 30)] == [2, 2, 2, 1]
    assert supported[30][0][0].score == .9


def test_similar_kit_neighbor_with_a_better_match_does_not_block_return(monkeypatch):
    frames = {i: np.zeros((90, 120, 3), np.uint8) for i in [0, 3, 6, 9, 12]}
    boxes = {i: [Detection(i, 30, 10, 50, 70)] for i in frames}
    boxes[0].append(Detection(0, 5, 10, 25, 70))
    # A stationary active track holds the right-hand body. The returning
    # player moved towards it while hidden, with no intervening detection.
    boxes[12].append(Detection(12, 15, 10, 35, 70))
    monkeypatch.setattr(flow, "_flow_boxes", lambda images, a, b, previous: list(previous))
    mapper = SimpleNamespace(to_field=lambda f, xy: np.array(xy) / 10.)
    roster = {key: SimpleNamespace(team="A") for key in ("right", "left")}
    tracked, _ = flow.associate(frames, boxes, mapper, roster, 0, 30., lambda _: None)
    assert tuple(tracked[12]["left"]) == (15, 10, 35, 70)
    assert tuple(tracked[12]["right"]) == (30, 10, 50, 70)
    assert all(set(tracked[f]) == {"right"} for f in [3, 6, 9])


def test_motion_behind_center_does_not_override_a_set_passer():
    center = SimpleNamespace(y=30.)
    behind = SimpleNamespace(y=30.1)
    shotgun = SimpleNamespace(y=30.9)
    track = SimpleNamespace(frames=[
        SimpleNamespace(t=-.1*i, players={"motion": SimpleNamespace(s=5.),
                                         "set": SimpleNamespace(s=8. if i == 1 else .2)})
        for i in range(1, 6)
    ])
    assert _snap_alignment(track, "set", shotgun, center, 5.) < _snap_alignment(
        track, "motion", behind, center, 3.)
    track.frames.clear()
    assert _snap_alignment(track, "motion", behind, center, 3.) < _snap_alignment(
        track, "set", shotgun, center, 5.)


def test_low_confidence_recovery_needs_two_anchors_and_both_motion_cues():
    first, middle, last = (0, 10, 22, 60), (5, 10, 27, 60), (10, 10, 32, 60)
    color = np.array([60., 80., 100.])
    observations = {
        0: [(np.array([10., 10.]), first, color, .8)],
        3: [(np.array([11., 10.]), middle, color, .06)],
        6: [(np.array([12., 10.]), last, color, .9)],
    }

    def recover(with_end=True):
        tracked = {0: {"a": first}, 3: {}, 6: {"a": last} if with_end else {}}
        flow._recover_gaps(tracked, observations, ["a"], ["A"], {"A": color}, 30.)
        return tracked[3]

    assert recover() == {"a": middle}
    assert recover(False) == {}
    observations[3] = [(np.array([13., 10.]), middle, color, .06)]
    assert recover() == {}
    observations[3] = [(np.array([11., 10.]), (30, 10, 52, 60), color, .06)]
    assert recover() == {}


def test_short_identity_detour_reuses_only_confirmed_sightings():
    near, far = (0, 10, 24, 80), (10, 40, 36, 110)
    tracked = {0: {"a": near, "b": far}, 1: {"a": far}, 2: {"a": far, "b": near},
               3: {"b": near}, 4: {"b": near}, 5: {"a": near, "b": far}}
    observations = {f: [(np.array([20., 10.]), near, None, .9),
                        (np.array([21., 13.]), far, None, .8)] for f in tracked}
    observations[3][0] = (np.array([20., 10.]), near, None, .2)
    assert flow._repair_detours(tracked, observations, ["a", "b"], 10, 0) == 0
    observations[3][0] = (np.array([20., 10.]), near, None, .9)
    assert flow._repair_detours(tracked, observations, ["a", "b"], 10, 0) == 1
    assert tracked[1] == {}
    assert all(tracked[f] == {"a": near} for f in (2, 3, 4))
    assert tracked[0] == tracked[5] == {"a": near, "b": far}


def test_fractional_source_clock_keeps_gap_edges_without_filling_absence():
    from gridiron_tracking.auto_identity import resample

    mapper = SimpleNamespace(to_field=lambda f, xy: np.asarray(xy))
    boxes = {f: {"a": (f, 0, f+2, 20)} for f in (0, 30, 60, 90)}
    frames = resample(["a"], boxes, mapper, fps=30000/1001, snap=0, first=0, last=90)
    assert [(f.t, f.players["a"].x) for f in frames if "a" in f.players] == [
        (0., 1.), (1., 31.), (2., 61.), (3., 91.)]


def test_edge_entrant_requires_space_persistence_and_separate_teammate_sightings():
    frames = {i: np.zeros((120, 230, 3), np.uint8) for i in range(9)}
    centers = {"a": np.array([200.]), "b": np.array([55.])}
    left, right = (120, 20, 141, 70), (160, 20, 190, 70)
    detections = {i: (10*(i-1), 20, 10*(i-1)+24, 80) for i in range(1, 9)}

    def check(*, capacity=2, duration=8, teammate_seen=True, sideline=False):
        roster = {"p00": SimpleNamespace(team="a"), "p01": SimpleNamespace(team="b")}
        tracked = {i: {"p01": right} for i in frames}
        tracked[0]["p00"] = left
        if teammate_seen:
            for i in frames:
                tracked[i]["p00"] = left
        obs = {i: [(np.array([15.+i*.3, 1. if sideline else 30.]),
                    detections[i], centers["a"], .89)] for i in range(1,duration+1)}
        for i in obs:
            if teammate_seen:
                obs[i].append((np.array([26.,30.]),left,centers["a"],.85))
        entries = flow._late_entries(tracked, obs, frames, roster, centers, 0, 10., capacity, (0.,53.3))
        assert len(roster) == 2 + len(entries)
        assert "p02" not in tracked[0]
        if entries:
            assert roster["p02"].team == "a"
            assert all(tracked[i]["p02"] == box for i,box in detections.items())
        return entries

    assert check()[0]["observations"] == 8
    assert check(capacity=1) == []
    assert check(teammate_seen=False) == []
    assert check(duration=4) == []
    assert check(sideline=True) == []


def test_nested_boxes_need_a_distinct_torso_with_two_sided_support(monkeypatch):
    frames = {i: np.zeros((100, 160, 3), np.uint8) for i in range(3)}
    color = np.array([180.])
    monkeypatch.setattr(flow, "kit_color", lambda image,d: color)
    mapper = SimpleNamespace(to_field=lambda f,xy: np.asarray(xy)/15.)
    right, left = (50, 20, 95, 90), (45, 20, 80, 90)
    expected = np.array([62.5,90])/15.

    def recover(box, both=True):
        tracked = {0: {"left": left}, 1: {"right": right}, 2: {"left": left} if both else {}}
        obs = {i: [(expected,left,color,.9)] for i in (0,2)}
        rows = {1:[Detection(1,*box,.22)]}
        flow._recover_overlaps(tracked, frames, obs, rows, mapper, ["left"], ["a"], {"a": color}, 10.)
        return tracked[1].get("left")

    assert recover(left) == left
    assert recover(left, both=False) is None
    assert recover((49, 19, 90, 90)) is None
    assert recover((46, 20, 78, 62)) is None


def test_edge_returns_still_require_field_and_uniform_support():
    edge, inside = (0, 20, 20, 90), (30, 20, 55, 90)
    colors = {"light": np.array([190.]), "dark": np.array([55.])}

    def recover(box, color, y):
        tracked = {0: {"p": edge}, 9: {}, 11: {"p": inside}}
        observations = {0: [(np.array([20.,30.]),edge,colors["dark"],.88)],
                        9: [(np.array([21.,y]),box,color,.6)],
                        11: [(np.array([21.,30.]),inside,colors["dark"],.9)]}
        flow._recover_gaps(tracked, observations, ["p"], ["dark"], colors, 10., width=120)
        return tracked[9]

    assert recover(edge,colors["dark"],30.) == {"p": edge}
    assert recover(inside,colors["dark"],30.) == {}
    assert recover(edge,colors["light"],30.) == {}
    assert recover(edge,colors["dark"],31.) == {}


def test_contact_requires_a_real_crop_and_continuous_distinct_kit(monkeypatch):
    light = np.array([205., 128., 128., 256., 256.])
    dark = np.array([45., 128., 128., 256., 256.])
    centers = {"light": light, "dark": dark}
    roster = {p: SimpleNamespace(team="dark" if p != "runner" else "light")
              for p in ("left", "right", "runner")}
    monkeypatch.setattr(flow, "kit_color", lambda image, d: light)
    crop = (50, 35, 115, 85)

    def pile(*, detected=True, interrupted=False, same_kit=False, rivals=True):
        frames = {f: np.full((110,170,3), 40, np.uint8) for f in range(7)}
        for f, image in frames.items():
            if interrupted and f == 3:
                continue
            image[44:76, 61:104] = 215
        tracked = {f: {"left": (26, 25, 74, 94), "right": (98, 18, 145, 96)}
                   for f in frames}
        tracked[0]["runner"] = (44, 28, 107, 86)
        proposals = {f: [] for f in frames}
        if detected:
            proposals[6].append(Detection(6, *crop, score=.08))
        if same_kit:
            tracked[6]["other"] = (59, 30, 115, 86)
            roster["other"] = SimpleNamespace(team="light")
        if not rivals:
            tracked[6] = {}
        result = flow._recover_contact(tracked, frames, proposals, roster, centers, 0, 10.)
        assert all("runner" not in tracked[i] for i in range(1, 6))
        if result:
            assert tracked[6]["runner"] == crop
        return result

    assert pile() == [dict(playerId="runner", frame=6, detectorScore=.08, start=0)]
    assert not pile(detected=False)
    assert not pile(interrupted=True)
    assert not pile(same_kit=True)
    assert not pile(rivals=False)


def test_briefly_hidden_set_player_does_not_jump_to_a_distant_blocker(monkeypatch):
    monkeypatch.setattr(flow, "_flow_boxes", lambda images, a, b, previous: list(previous))
    mapper = SimpleNamespace(to_field=lambda f, xy: np.asarray(xy) / 10.)
    frames = {i: np.zeros((100, 180, 3), np.uint8) for i in range(3)}
    roster = {"back": SimpleNamespace(team="a")}
    boxes = {0: [Detection(0, 26, 10, 61, 90)], 1: [], 2: [Detection(2, 49, 10, 84, 90)]}
    tracks, _ = flow.associate(frames, boxes, mapper, roster, 0, 10., lambda _: None)
    assert not tracks[2]
    boxes[2] = [Detection(2, 31, 10, 66, 90)]
    tracks, _ = flow.associate(frames, boxes, mapper, roster, 0, 10., lambda _: None)
    assert tracks[2]["back"] == (31, 10, 66, 90)


def test_dormant_track_cannot_return_on_a_wide_merged_pile(monkeypatch):
    color = np.array([185., 128., 128., 256., 256.])
    monkeypatch.setattr(flow, "_flow_boxes", lambda images, a, b, previous: list(previous))
    mapper = SimpleNamespace(to_field=lambda f, xy: np.asarray(xy) / 10.)
    frames = {i: np.zeros((100, 220, 3), np.uint8) for i in range(15)}
    roster = {"runner": SimpleNamespace(team="a"), "defender": SimpleNamespace(team="b")}
    boxes = {i: [Detection(i, 165, 18, 196, 86)] for i in frames}
    boxes[0].insert(0, Detection(0, 55, 20, 85, 88))
    boxes[14].append(Detection(14, 10, 26, 130, 88))
    # Differentiate the two formation kits without relying on image preprocessing.
    monkeypatch.setattr(flow, "kit_color", lambda image, d: color if d.x1 < 150 else color - 80.)
    tracks, _ = flow.associate(frames, boxes, mapper, roster, 0, 10., lambda _: None)
    assert "runner" not in tracks[14]
    boxes[14][-1] = Detection(14, 55, 20, 85, 88)
    tracks, _ = flow.associate(frames, boxes, mapper, roster, 0, 10., lambda _: None)
    assert tracks[14]["runner"] == (55, 20, 85, 88)


def test_detour_ignores_weak_boundary_boxes_without_relabeling_them():
    near, far = (0, 10, 24, 80), (10, 40, 36, 110)
    tracked = {0: {"a": near, "b": far}, 1: {"a": far}, 2: {"a": far, "b": near},
               3: {"a": far, "b": near}, 4: {"a": far, "b": near}, 5: {"a": far, "b": near},
               6: {"b": near}, 7: {"b": near}, 8: {"a": near, "b": far}}
    observations = {f: [(np.array([20., 10.]), near, None, .18 if f == 2 else .9),
                        (np.array([21., 13.]), far, None, .8)] for f in tracked}
    assert flow._repair_detours(tracked, observations, ["a", "b"], 10, 0) == 0
    observations[5][1] = (np.array([21., 13.]), far, None, .25)
    assert flow._repair_detours(tracked, observations, ["a", "b"], 10, 0) == 1
    assert tracked[1] == {}
    assert tracked[2] == {"b": near}
    assert all(tracked[f] == {"a": near} for f in range(3, 8))


def test_occluded_feet_retain_image_identity_but_cannot_yield_field_measurements():
    from gridiron_tracking.auto_identity import _hidden_feet, resample

    mapper = SimpleNamespace(to_field=lambda f, xy: np.asarray(xy) / 10)
    full = (50, 50, 100, 200)
    cropped = (50, 50, 100, 165)
    blocker = (60, 105, 120, 245)
    for count in (1, 2):
        boxes = {0: {"a": full}, count+1: {"a": full}}
        for i in range(1, count+1):
            boxes[i] = {"a": cropped}
        assert not _hidden_feet(boxes, 10)
        for i in range(1, count+1):
            boxes[i]["b"] = blocker
        hidden = _hidden_feet(boxes, 10)
        assert hidden == {"a": set(range(1, count+1))}
        output = resample(["a", "b"], boxes, mapper, fps=10, snap=0, first=0,
                          last=count+1, hidden_feet=hidden)
        assert all("a" in output[i].players for i in (0, -1))
        for i in range(1, count+1):
            assert boxes[i]["a"] == cropped
            assert "a" not in output[i].players and "b" in output[i].players
        # A player lowering their head into a crouch keeps the same feet.
        boxes[1]["a"] = (50, 85, 100, 200)
        assert 1 not in _hidden_feet(boxes, 10).get("a", ())


def test_little_overlap_at_the_ankles_does_not_hide_an_observation():
    from gridiron_tracking.auto_identity import _hidden_feet

    full = (50, 50, 100, 200)
    boxes = {0: {"a": full}, 1: {"a": (50, 50, 100, 165), "b": (60, 160, 120, 245)}, 2: {"a": full}}
    assert not _hidden_feet(boxes, 10)
