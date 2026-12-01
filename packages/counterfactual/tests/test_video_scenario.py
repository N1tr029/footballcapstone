from types import SimpleNamespace
from gridiron_counterfactual.forecast import with_alternative_ball
from gridiron_tracking.contract import Ball,PlayTrack,RosterEntry,PlayerFrame,TrackingFrame
from gridiron_tracking.hindsight import nfl_ids


def test_hypothetical_throw_keeps_source_and_predictions_and_claims_no_catch():
    roster={pid:RosterEntry(id=pid,team='A',label=pid) for pid in ['p1','p2']}
    source=PlayTrack(meta={'source':'vision','passResult':'C','ball':{'carriers':{'1':'p1','2':'p1','3':'p2'}}},roster=roster,
        frames=[TrackingFrame(t=0,players={'p1':PlayerFrame(1,1)},ball=Ball(1,1)),
                TrackingFrame(t=.1,players={'p1':PlayerFrame(2,1)},ball=Ball(2,1),events=['pass_forward']),
                TrackingFrame(t=.2,players={'p2':PlayerFrame(20,20)},ball=Ball(20,20),events=['pass_outcome_caught'])])
    predicted=PlayTrack(meta={'source':'simulated'},roster=roster,
        frames=[TrackingFrame(t=.2,players={'p2':PlayerFrame(10,5)}),TrackingFrame(t=.3,players={'p2':PlayerFrame(12,7)})])
    before=source.to_json();prediction_before=predicted.to_json()
    recommendation=SimpleNamespace(call=SimpleNamespace(type="pass"),evidence={'best_alternative_receiver_id':nfl_ids(source)['p2']})
    scenario=with_alternative_ball(source,predicted,recommendation)
    assert source.to_json()==before and predicted.to_json()==prediction_before
    assert scenario.frames[0].ball==source.frames[0].ball
    assert scenario.frames[-1].ball.x==12 and scenario.frames[-1].ball.y==7
    assert scenario.frames[-1].ball.source=='model_alternative_path'
    assert scenario.meta['passResult']=='unknown'
    assert scenario.meta['ball']['carriers']=={'1':'p1','2':'p1'}
    assert not any('pass_outcome_caught' in f.events for f in scenario.frames)
