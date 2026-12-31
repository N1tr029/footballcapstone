"""Check speed comparisons without requiring real footage or model weights."""
import hashlib
import json
import sqlite3

import pytest

from scripts.compare_tracking_runs import report


def run(root, vid, seconds, *, video=b"same", state="done", stage="computed", position=6):
    folder = root / "runs"
    name = f"upload_{vid}_01"
    (folder / name).mkdir(parents=True)
    (root / "uploads").mkdir()
    (root / "uploads" / (vid+".mp4")).write_bytes(video)
    data = {"meta":{"clip":{"name":name,"start_frame":0,"stop_frame":1,"snap_source_frame":0},
                    "identity":{"sourceBoxes":{"0":{"p":[0,0,10,20]}}}},
            "frames":[{"players":{"p":{"x":position}}}], "roster":{"p":{"team":"teamA"}}}
    (folder/name/"track.json").write_text(json.dumps(data))
    job = {"videoId":vid,"started":1,"finished":1+seconds,"attempt":1,"state":state,
           "result":{"plays":[{"clip":name,"hasTrack":True,"stageSeconds":{"detection":1.},
              "stages":{"detect":stage,"register":"computed+propagated","track":"computed"}}]}}
    db = sqlite3.connect(folder/"video-jobs.sqlite3")
    with db:
        db.execute("CREATE TABLE jobs(video_id TEXT,kind TEXT,document TEXT)")
        db.execute("INSERT INTO jobs VALUES(?,?,?)",(vid,"analyze",json.dumps(job)))
    db.close()
    return root


def test_different_ids_same_footage_link_to_the_same_marks(tmp_path):
    before=run(tmp_path/"a","aaaaaaaaaaaa",10)
    after=run(tmp_path/"b","bbbbbbbbbbbb",7)
    marks={"sourceSha256":hashlib.sha256(b"same").hexdigest(),"clip":"different",
           "sourceWidth":100,"sourceHeight":100,
           "frames":{"0":{"athletes":[{"x":5,"y":6,"team":"teamA"}]}}}
    (tmp_path/"case-fast-labels.json").write_text(json.dumps(marks))
    row, = report(before,after,tmp_path)
    assert row["changePercent"] == -30
    assert row["changedOutputs"] == []
    assert row["after"]["plays"][0]["visibility"]["matched"] == 1


@pytest.mark.parametrize("params", [{"stage":"cached"},{"state":"failed"},{"video":b"changed"}])
def test_reject_invalid_speed_comparison(tmp_path,params):
    before=run(tmp_path/"a","aaaaaaaaaaaa",10)
    after=run(tmp_path/"b","bbbbbbbbbbbb",3,**params)
    with pytest.raises(ValueError):
        report(before,after,tmp_path)


def test_full_track_change_is_reported_even_when_all_boxes_match(tmp_path):
    before=run(tmp_path/"a","aaaaaaaaaaaa",10)
    after=run(tmp_path/"b","bbbbbbbbbbbb",9,position=7)
    row, = report(before,after,tmp_path)
    assert row["changedOutputs"] == ["play 1 frames"]
    assert "visibility" not in row["after"]["plays"][0]
