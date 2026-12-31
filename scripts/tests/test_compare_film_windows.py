import pytest
from scripts.compare_film_windows import compare_recording, totals


def film(*spans, fps=10):
    return dict(id="test", game="g", view="sideline", shots=[
        dict(ordinal=i, start=a, stop=b, state=state, fps=fps) for i, (a,b,state) in enumerate(spans, 1)])


def test_changed_cuts_do_not_get_credit_for_an_entire_original_play():
    original = film((0, 50, "film"), (50, 100, "ready"), (120, 140, "film"))
    current = film((20, 40, "ready"), (40, 55, "film"), (55, 110, "ready"), (120, 140, "ready"))
    stats = totals([compare_recording(original, current)])
    assert stats["nowComplete"] == 1 and stats["nowPartial"] == 2
    assert stats["originalSeconds"] == 12
    assert stats["previousReplaySeconds"] == 5
    assert stats["retainedReplaySeconds"] == 4.5
    assert stats["currentReplaySeconds"] == 8.5
    assert stats["additionalReplaySecondsOutsideOriginal"] == 1


def test_disappearing_and_new_windows_remain_separate():
    empty, playable = film(), film((0, 30, "ready"))
    stats = totals([compare_recording(playable, empty), compare_recording(empty, playable)])
    assert stats["nowNone"] == 1
    assert stats["currentReplaySeconds"] == 0
    assert stats["additionalReplaySecondsOutsideOriginal"] == 3


def test_analysis_losses_do_not_disappear_when_another_shot_qualifies():
    original = film((0, 10, "ready"), (10, 20, "ready"), (20, 30, "ready"))
    current = film((0, 10, "ready"), (10, 20, "ready"), (20, 29, "ready"))
    for before, after, value in zip(original["shots"], current["shots"], (True, False, True)):
        before["analysisReady"] = value
        after["analysisReady"] = not value
    changes = compare_recording(original, current)["analysisChangesOnIdenticalWindows"]
    assert [(c["originalShot"], c["current"]) for c in changes] == [(1, False), (2, True)]


def test_reject_overlap_and_changes_to_the_source_clock():
    source = film((0, 100, "ready"))
    with pytest.raises(ValueError, match="overlapping"):
        compare_recording(source, film((0, 60, "ready"), (50, 100, "ready")))
    with pytest.raises(ValueError, match="clocks"):
        compare_recording(source, film((0, 100, "ready"), fps=30))


def test_saved_maps_exclude_trailing_frames_after_camera_loss(tmp_path, monkeypatch):
    import json
    from scripts import compare_film_windows as comparison

    name = "upload_123456789abc_01"
    video = dict(film((0, 10, "ready")), sha256="digest")
    job = dict(videoId="123456789abc", result={"plays": [dict(clip=name, hasTrack=True)]})
    monkeypatch.setattr(comparison, "jobs", lambda root: {"digest": job})
    for root, frames in [("a", [1, 2, 3]), ("b", [2, 3, 4, 5, 6])]:
        path = tmp_path / root / "test/runs" / name
        path.mkdir(parents=True)
        maps = {i: [[1,0,0], [0,1,0], [0,0,1]] for i in frames}
        maps[7] = None
        (path / "preview-plan.json").write_text(json.dumps(dict(start=0, stop=10, maps=maps)))
    stats = comparison.camera_seconds(video, video, [tmp_path/"a", tmp_path/"b"])
    assert stats == dict(original=1, previous=.3, retained=.2, currentInOriginal=.5, currentOutsideOriginal=0)
    with pytest.raises(ValueError, match="does not match"):
        comparison.camera_seconds(video, dict(video, sha256="wrong"), [tmp_path/"a", tmp_path/"b"])
