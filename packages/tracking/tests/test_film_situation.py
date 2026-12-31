from types import SimpleNamespace

import numpy as np
import pytest

from gridiron_tracking import scoreboard
from gridiron_tracking.contract import PlayerFrame, TrackingFrame
from gridiron_tracking.film_read import analyze


def word(text, x, y=.55, h=.10, confidence=.95):
    return dict(text=text, confidence=confidence, x=x-.02, y=y-h/2, width=.04, height=h)


def test_stacked_possession_flag_changes_score_sign_and_requires_both_digits():
    common = [word("13:27", .5), word("2nd", .5, .71),
              word("7", .415, .58, .31), word("10", .58, .58, .31)]
    left = word("1st & 10", .35, .29)
    assert scoreboard.parse([*common, left]) == dict(down=1, distance="10", period="2",
                                                      seconds=807, margin=-3, offenseScore=7, defenseScore=10)
    assert scoreboard.parse([*common, word("3RD AND G", .61, .28)])["margin"] == 3
    assert "margin" not in scoreboard.parse([*common[:-1],left])


def test_row_score_needs_one_possession_marker():
    strip = np.zeros((223, 1800, 3), np.uint8)
    words = [word("24", .336, h=.15), word("10", .53, h=.15), word("4th", .586),
             word(":04", .636), word("3rd", .74), word("&", .77), word("Goal", .8)]
    assert "margin" not in scoreboard.parse(words, strip)
    strip[97:101, 920:990] = (0,210,240)
    assert scoreboard.parse(words, strip) == dict(down=3, distance="Goal", seconds=4, period="4", margin=-14,
                                                   offenseScore=10, defenseScore=24)
    strip[97:101, 570:640] = (0,210,240)
    assert "margin" not in scoreboard.parse(words, strip)


def test_scoreline_requires_agreement_on_both_scores():
    a = dict(down=2, distance="4", margin=-3, offenseScore=0, defenseScore=3)
    b = dict(a, offenseScore=14, defenseScore=17)
    result = scoreboard.consensus({6:a, 12:a}, 30)
    assert result["hasScores"] and result["offenseScore"] == 0 and result["defenseScore"] == 3
    partial = scoreboard.consensus({6:a, 12:b}, 30)
    assert partial["margin"] == -3 and "offenseScore" not in partial and not partial.get("hasScores")


def test_conflicting_graphics_and_unsupported_digits_abstain():
    assert not scoreboard.parse([word("2nd & 7", .2), word("4th & 1", .74)])
    assert not scoreboard.parse([word("3rd & 1", .27, confidence=.2)])
    assert not scoreboard.parse([word("2nd", .4), word("4:01", .5), word("20", .2)])
    a = dict(down=3, distance="Goal", period="2", seconds=189, margin=0)
    b = dict(a, seconds=188)
    assert not scoreboard.consensus({2:a}, 30)
    assert not scoreboard.consensus({2:a, 11:b, 20:dict(b,down=1)}, 30)
    confirmed = scoreboard.consensus({2:a, 11:b}, 30)
    assert confirmed["clock"] == "3:08" and confirmed["hasMargin"] and confirmed["margin"] == 0
    conflict = scoreboard.consensus({2:b, 11:dict(a, margin=7)}, 30)
    assert "clock" not in conflict and "margin" not in conflict


def test_distance_cell_letter_confusions_still_need_two_matching_frames():
    reads = {f:scoreboard.parse([word(t, .4)]) for f,t in
             [(15, "2ND & IO"), (22, "2ND AND 10"), (30, "2ND a IO")]}
    assert not reads[30]
    assert scoreboard.consensus(reads,30) == dict(down=2, distance="10", frames=[15,22], hasMargin=False)
    assert not scoreboard.parse([word("IO", .4)])
    assert not scoreboard.consensus({**reads, 30:dict(down=2,distance="11")},30)


def test_background_subset_matches_full_frame_selection():
    frames = dict.fromkeys(range(0,120,3))
    chosen = scoreboard.sample_indices(frames,29.97,92)
    assert len(chosen) == 3
    assert scoreboard.sample_indices(dict.fromkeys(chosen),29.97,92) == chosen


def test_ocr_uses_distinct_source_frames_through_snap_only(monkeypatch):
    frames = {i:np.full((60,100,3),i,np.uint8) for i in range(40)}
    scanned = []
    monkeypatch.setattr(scoreboard.jerseys, "native_binary", lambda cache:None)
    monkeypatch.setattr(scoreboard.shutil, "which", lambda _: "local")
    def probe(strip, *_):
        scanned.append(int(strip[0,0,0]))
        return [word("3rd & 9", .6)]
    monkeypatch.setattr(scoreboard,"_captions",probe)
    score = scoreboard.read(frames,30,24)
    assert score["frames"] == scanned and max(scanned) == 24 and len(scanned)==3
    assert not scoreboard.read(frames,30,0)
    scanned.clear()
    chosen = scoreboard.sample_indices(frames, 30)
    subset = {i: frames[i] for i in chosen}
    assert scoreboard.read(subset, 30, sampled=True)["frames"] == scanned == chosen


def formation(dx=-3, dy=0, depth=1, width=26):
    offense = {f"o{i}":(49,y) for i,y in enumerate((12,23,25,27,29,40))}
    defense = {f"d{i}":(54,y) for i,y in enumerate((8,20,26,30,43))}
    defense["key"] = (50+depth,width)
    roster = {pid:SimpleNamespace(team="attack" if pid in offense else "other")
              for pid in (*offense,*defense)}
    base = {**offense,**defense}
    frames, boxes = [], {}
    for i in range(-3,16):
        players = {pid:PlayerFrame(x,y) for pid,(x,y) in base.items()}
        players["key"].x += dx*max(i,0)/10
        players["key"].y += dy*max(i,0)/10
        frames.append(TrackingFrame(t=i/10,players=players))
        boxes[str(90+3*i)] = {pid:[1,2,3,4] for pid in players}
    meta = dict(clip=dict(snap_source_frame=90),fps_in=30,identity=dict(sourceBoxes=boxes),
                registration=dict(trustworthy=True),possessionTeam="attack",defensiveTeam="other",
                scoreboard=dict(down=3,distance="6",frames=[82,87]))
    return SimpleNamespace(roster=roster,frames=frames,meta=meta), SimpleNamespace(
        line_source="broadcast",line_of_scrimmage=50,sides=SimpleNamespace(confidence=.95,method="lines"))


@pytest.mark.parametrize("motion, expected, lane", [
    ({}, "penetration", "middle"),
    (dict(dx=3, depth=4, width=12), "bail", "left"),
    (dict(dx=.5, dy=-3, depth=5, width=40), "shift", "right")])
def test_same_down_changes_read_with_observed_motion(motion, expected, lane):
    t,r=formation(**motion)
    result=analyze(t,r)
    assert result["kind"]==expected and result["lane"]==lane and result["defender"]=="key"
    assert result["snapSourceFrame"]==90 and result["readSourceFrame"]==123
    t.frames[-1].players["key"].x=111
    assert analyze(t,r)==result


@pytest.mark.parametrize("issue", ["snap","calibration","release","sparse","gap","jump","weak","conflict","hidden"])
def test_withhold_motion_but_keep_scoreboard(issue):
    t,r=formation()
    if issue=="snap": t.meta["clip"]["snap_source_frame"]=None
    if issue=="calibration": t.meta["tracking_quality"]={"cameraWarnings":["drift"]}
    if issue=="release": t.frames[8].events=["pass_forward"]
    if issue=="weak": r.sides.confidence=.3
    if issue=="sparse":
        for f in t.frames:
            for k in ("d1","d2","d3"):f.players.pop(k)
    if issue=="gap":
        for k,boxes in t.meta["identity"]["sourceBoxes"].items():
            if int(k)>95:boxes.pop("key")
    if issue=="jump":t.frames[9].players["key"].x=73
    if issue=="conflict":t.meta["broadcast"]={"measured_gap_yards":2.2}
    if issue=="hidden":
        t.meta["identity"]["observationChecks"]={"hiddenFeet":{"key":list(range(91,150))}}
    read=analyze(t,r)
    assert "kind" not in read and read["reason"] and read["scoreboard"]["down"]==3


def test_pointer_only_marks_a_real_observation_at_the_original_resolution():
    track, report = formation()
    track.meta["clip"]["image_size"] = [200,100]
    track.meta["identity"]["sourceBoxes"]["111"].pop("key")
    read = analyze(track, report)
    marks = {m["frame"]:m["box"] for m in read["marks"]}
    assert marks[90] == [.005,.02,.015,.04] and 111 not in marks
    assert max(marks) == read["readSourceFrame"]
