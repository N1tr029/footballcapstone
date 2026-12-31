import copy
import json
from collections import Counter, OrderedDict

from fastapi.testclient import TestClient

import api.main as main
from api.play_review import summaries, suggested
from api.store import PlayStore


def test_existing_run_recommendations_are_not_hidden_for_lack_of_animation():
    store=PlayStore()
    entries={r['playId']:r for r in summaries(store)}
    ids=['2022090800_933','2022090800_1736','2022090800_2506','2022090800_2839','2022090800_3362']
    for pid in ids:
        assert entries[pid]['reviewOnly']
        assert entries[pid]['decision']=='suggest_pass_next_time'
        assert entries[pid]['reason']==store.report(pid)['recommendation_reason']
        assert 'play-by-play' in entries[pid]['caveat']
        assert suggested(store,pid) is None, 'A written recommendation must not invent replay frames.'
    # All 72 original pass and play-by-play verdicts remain available alongside
    # the 43 short-movement reviews added for runs, scrambles and sacks.
    assert len(entries) == 115
    assert Counter((e["decision"], e["reviewOnly"]) for e in entries.values()) == {
        ("target_was_reasonable", False): 51,
        ("consider_alternative", False): 11,
        ("suggest_run_play", False): 5,
        ("suggest_pass_next_time", True): 5,
        ("consider_run_lane", False): 29,
        ("consider_earlier_pass", False): 3,
        ("no_clear_spatial_improvement", True): 11,
    }
    for pid, entry in entries.items():
        animation = suggested(store, pid)
        if entry["reviewOnly"]:
            assert animation is None, pid
        else:
            assert animation and animation["simulated"] and animation["suggested"], pid
            assert animation["recommendation"]["decision"] == entry["decision"], pid


def test_unavailable_pass_model_keeps_the_saved_verdict_as_text(monkeypatch):
    from api import play_review
    from gridiron_counterfactual import spatial_review

    store = PlayStore()
    pid = "2022090800_2884"
    report = dict(store.report(pid), recommendation_reason="Independent saved verdict.")
    monkeypatch.setitem(store.reports, pid, report)
    # Use a private cache so this unavailable-model case cannot affect other tests.
    monkeypatch.setattr(play_review, "_cache", OrderedDict())
    calls = []

    def unavailable(doc, saved):
        calls.append(saved)
        raise FileNotFoundError("coordinate model missing")

    def unexpected(doc):
        raise AssertionError("A spatial decision must not replace a saved pass verdict")

    monkeypatch.setattr(play_review, "generate", unavailable)
    monkeypatch.setattr(spatial_review, "review", unexpected)
    assert suggested(store, pid) is None
    assert calls == [report]
    game = store.games[2022090800]
    monkeypatch.setattr(game, "plays", [play for play in game.plays if play.id == pid])
    entry = next(r for r in summaries(store) if r["playId"] == pid)
    assert entry["reviewOnly"] and entry["decision"] == report["decision"]
    assert entry["reason"] == report["recommendation_reason"]


def test_runtime_animation_and_recommendation_endpoint_keep_the_saved_verdict():
    store=PlayStore()
    for pid, report in store.reports.items():
        result=suggested(store,pid)
        if result:
            assert result['recommendation']['decision']==report['decision'],pid


def test_summary_does_not_expose_reports_without_the_original_play(tmp_path):
    reports=tmp_path/'reports.jsonl'
    reports.write_text(json.dumps({'game_id':1,'play_id':2,'decision':'suggest_pass_next_time'})+'\n')
    store=PlayStore(str(tmp_path/'missing'),str(reports),str(tmp_path/'missing.jsonl'))
    assert summaries(store)==[]


def test_one_broken_play_does_not_hide_other_suggestions(tmp_path):
    store=PlayStore();before=summaries(store)
    path=tmp_path/'1_2.json';path.write_text('{invalid json')
    store.play_files['1_2']=path
    game=next(iter(store.games.values()))
    game.plays.append(game.plays[0].model_copy(update={'id':'1_2'}))
    assert summaries(store)==before


def test_call_can_change_without_reusing_a_cached_old_verdict(monkeypatch):
    store=PlayStore()
    pid=next(pid for pid,report in store.reports.items() if report['decision']=='suggest_run_play' and pid not in store.suggested)
    first=copy.deepcopy(suggested(store,pid));assert first['recommendation']['decision']=='suggest_run_play'
    report=copy.deepcopy(store.report(pid));report['decision']='target_was_reasonable'
    monkeypatch.setitem(store.reports,pid,report)
    assert suggested(store,pid)['recommendation']['decision']=='target_was_reasonable'


def test_api_exposes_real_recommendation_without_switching_or_fake_frames(monkeypatch):
    store=PlayStore();monkeypatch.setattr(main,'store',store)
    with TestClient(main.app) as client:
        pid='2022090800_933'
        before=client.get('/plays/'+pid).json()
        entry=next(r for r in client.get('/suggested').json()['plays'] if r['playId']==pid)
        assert entry['reviewOnly'] and entry['decision']=='suggest_pass_next_time'
        rec=client.get('/plays/'+pid+'/recommendation').json()
        assert rec['call']['type']=='pass' and rec['confidence']=='low'
        assert rec['expected_value'] is None and rec['outcomes']==[]
        assert client.get('/plays/'+pid).json()==before
