import copy
import json
import math

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api import scenarios, play_review
from api.store import PlayStore


@pytest.fixture
def play():
    # A receiver keeps moving while the ball travels; the defense is untouched.
    return {"schemaVersion":1,"gameId":123,"playId":45,"snapFrameId":1,"frameRate":10,
            "players":[{"nflId":1,"name":"QB","side":"offense","position":"QB"},
                       {"nflId":2,"name":"WR","side":"offense","position":"WR"},
                       {"nflId":3,"name":"CB","side":"defense","position":"CB"},
                       {"nflId":4,"name":"Guard","side":"offense","position":"G"}],
            "frames":[{"frameId":i+1,"event":"ball_snap" if i==0 else "pass_forward" if i==5 else "pass_outcome_caught" if i==20 else None,
                       "ball":{"x":40,"y":26,"s":0},
                       "players":[{"nflId":1,"x":40,"y":26,"s":0},
                                  {"nflId":2,"x":45+i*.2,"y":29,"s":2},
                                  {"nflId":3,"x":80,"y":35,"s":0},
                                  {"nflId":4,"x":42,"y":22,"s":0}]} for i in range(46)]}


def test_pass_preserves_source_prefix_and_players_and_has_no_fake_catch(play):
    before=copy.deepcopy(play);out=scenarios.create(play,"pass",2)
    assert play==before and out["frames"][:5]==play["frames"][:5]
    assert out["scenario"]["author"]=="user" and not out["suggested"]
    assert out["simulated"] and out["gameId"]==123 and out["playId"]==45
    assert all(a["players"]==b["players"] for a,b in zip(play["frames"],out["frames"]))
    assert not any("caught" in str(f.get("events")) for f in out["frames"][5:])
    end=out["frames"][-1];target=end["players"][1]
    assert end["ball"]["x"]==target["x"] and end["ball"]["y"]==target["y"]
    assert out["passResult"]=="" and "recommendation" not in out
    for a,b in zip(out["frames"][5:],out["frames"][6:]):
        assert math.hypot(a["ball"]["x"]-b["ball"]["x"],a["ball"]["y"]-b["ball"]["y"]) <= 2.4+1e-8


@pytest.mark.parametrize("direction",["left","middle","right"])
def test_run_moves_only_carrier_at_bounded_speed(play,direction):
    before=copy.deepcopy(play);out=scenarios.create(play,"run",direction=direction)
    assert play==before and out["frames"][:5]==play["frames"][:5]
    assert len(out["frames"])<=36
    for i,frame in enumerate(out["frames"]):
        assert frame["players"][1:]==play["frames"][i]["players"][1:]
        p=frame["players"][0]
        if i>=5:
            assert frame["ball"]["carrierNflId"]==1
            assert p["s"]<=7
            assert not frame["events"]
        if i>5:
            q=out["frames"][i-1]["players"][0]
            assert math.hypot(p["x"]-q["x"],p["y"]-q["y"])<=.7+1e-8


@pytest.mark.parametrize("pid",[1,3,4,999])
def test_invalid_receivers_rejected(play,pid):
    with pytest.raises(ValueError,match="receiver"):
        scenarios.create(play,"pass",pid)


def test_unready_video_and_bad_teams_blocked(play):
    play["sourceVideo"]={"url":"/video/clips/current/source-preview.mp4","snapSeconds":1,
                         "startSeconds": 12.5, "videoId":"123456abcdef"}
    assert not scenarios.options(play)["available"]
    play["analysisReady"]=True
    assert scenarios.create(play,"pass",2)["sourceVideo"]==play["sourceVideo"]
    for p in play["players"]:p["side"]="offense"
    assert not scenarios.options(play)["available"]


def test_endpoints_use_selected_play_and_do_not_mutate_disk(play,tmp_path,monkeypatch):
    path=tmp_path/"123_45.json";path.write_text(json.dumps(play));before=path.read_bytes()
    store=PlayStore(str(tmp_path));monkeypatch.setattr(main,"store",store)
    with TestClient(main.app) as c:
        assert c.get('/plays/123_45/what-if/options').json()['carrier']['nflId']==1
        r=c.post('/plays/123_45/what-if',json={'kind':'pass','playerNflId':2})
        assert r.status_code==200 and r.json()['scenario']['playerNflId']==2
        assert c.post('/plays/123_45/what-if',json={'kind':'pass','playerNflId':3}).status_code==422
        assert c.post('/plays/missing/what-if',json={'kind':'run'}).status_code==404
    assert path.read_bytes()==before


def test_missing_real_pass_exports_get_reviews_without_replacing_saved_ones():
    store=PlayStore()
    for pid in ['2022090800_1657','2022090800_1126','2022090800_2884']:
        result=play_review.suggested(store,pid)
        assert result and result['gameId']==2022090800 and result['playId']==int(pid.split('_')[1])
        original=json.loads(store.play_path(pid).read_text())
        assert result['players']==original['players']
        assert result['possessionTeam']==original['possessionTeam'] and result['defensiveTeam']==original['defensiveTeam']
        assert result['recommendation']['decision'] in {'consider_alternative','suggest_run_play','target_was_reasonable'}
    saved=next(iter(store.suggested))
    assert play_review.suggested(store,saved) is store.suggested[saved]


def test_dynamic_cache_invalidates_after_source_changes(play,tmp_path,monkeypatch):
    path=tmp_path/'123_45.json';path.write_text(json.dumps(play));store=PlayStore(str(tmp_path))
    calls=[]
    def generate(doc):
        calls.append(doc['playId']);return ({'playId':doc['playId']},{})
    monkeypatch.setattr(play_review,'generate',generate)
    assert play_review.dynamic_review(store,'123_45')[0]['playId']==45
    play_review.dynamic_review(store,'123_45');assert len(calls)==1
    play['description']='updated';path.write_text(json.dumps(play))
    play_review.dynamic_review(store,'123_45');assert len(calls)==2


def test_same_choices_work_on_automatic_video_and_unready_clips_stay_blocked():
    with TestClient(main.app) as c:
        prefix='/video/examples/nfl_sf_sea_auto'
        original=c.get(prefix+'/tracking').json()
        choices=c.get(prefix+'/what-if/options').json()
        for kind in ['pass','run']:
            response=c.post(prefix+'/what-if',json={'kind':kind,'playerNflId':choices['receivers'][0]['nflId']})
            assert response.status_code==200
            result=response.json()
            assert result['scenario']['author']=='user'
            assert (result['gameId'],result['playId'])==(original['gameId'],original['playId'])
            assert result['players']==original['players']
        blocked='/video/examples/nw_michigan_auto'
        assert not c.get(blocked+'/what-if/options').json()['available']
        assert c.post(blocked+'/what-if',json={'kind':'run'}).status_code==422
