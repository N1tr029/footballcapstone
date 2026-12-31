import pytest

from scripts import score_field_marks as field


def test_field_error_uses_inverse_projection_and_both_axes():
    # Field (10, 2) projects to pixel (23, 9) with this scaled matrix.
    h = [[4, 0, 6], [0, 6, 6], [0, 0, 2]]
    assert field.score_pixel(h, [23, 9], [7, 6]) == {"xy": [10., 2.], "error": 5.}
    with pytest.raises(ValueError, match="singular"):
        field.score_pixel([[0]*3]*3, [1, 1], [0, 0])


def test_marks_follow_source_frames_when_cuts_change(monkeypatch):
    marks = dict(recordings=[dict(id="film", sha256="good", landmarks=[
        dict(name="corner", expectedYards=[0, 0], samples=[
            dict(frame=37, pixel=[0, 0]), dict(frame=38, pixel=[1, 2])])])])
    report = dict(recordings=[dict(id="film", sha256="good")])
    identity = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
    monkeypatch.setattr(field, "camera_maps", lambda row, root: [(36, identity), (37, identity)])
    a, b = field.score(marks, report, None)
    assert a["measured"]["error"] == 0
    assert b["measured"] is None
    report["recordings"][0]["sha256"] = "other"
    with pytest.raises(ValueError, match="do not match"):
        field.score(marks, report, None)
