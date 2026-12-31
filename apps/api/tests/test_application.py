"""Application contracts that prevent silent team/roster/review regressions."""
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest
import api.video as video
import api.desktop as desktop
from api.main import app
from gridiron_tracking.clips import ClipSpec


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(video,'SPEC_DIR',tmp_path/'specs')
    monkeypatch.setattr(video,'RUNS',tmp_path/'runs')
    monkeypatch.setattr(video,'UPLOADS',tmp_path/'uploads')
    with TestClient(app) as client: yield client


def test_saved_automatic_example_runs_actual_shared_review(client):
    listing=client.get('/video/examples').json()['examples']
    sf=next(row for row in listing if row['name']=='nfl_sf_sea_auto')
    assert sf['analysisReady'] and sf['rosterSize']==22
    response=client.post('/video/examples/nfl_sf_sea_auto/review')
    assert response.status_code==200,response.text
    forecast=response.json()['forecast']
    assert forecast['simulated'] and forecast['simulationStartFrameId']>0
    assert len(forecast['players'])==22
    assert response.json()['recommendation']['confidence']=='low'
    scenario=forecast['provenance']['alternativeBall']
    assert not scenario['flightTimingModeled'] and scenario['outcome']=='unknown'
    simulated=forecast['frames'][forecast['simulationStartFrameId']-1:]
    assert all(frame['ball']['dataOrigin']=='model_alternative_path' and not frame['ball'].get('carrierNflId') for frame in simulated)
    target=next(p['nflId'] for p in forecast['players'] if p['trackId']==scenario['targetPlayerId'])
    endpoint=next(p for p in simulated[-1]['players'] if p['nflId']==target)
    assert abs(simulated[-1]['ball']['x']-endpoint['x'])<.5 and abs(simulated[-1]['ball']['y']-endpoint['y'])<.5  # display smoothing may shift the marker slightly
    assert not any('pass_outcome_caught' in f['events'] for f in simulated)
    assert 'sourceVideo' not in forecast, 'Saved examples must not advertise a missing local source'
    run=client.post('/video/examples/oregon_wsu_auto/review')
    assert run.status_code==422 and run.json()['detail']['analysisBlockers']


@pytest.mark.parametrize('roster',[
    {str(i):{'team':'teamA' if i<12 else 'teamB'} for i in range(23)},
    {str(i):{'team':'teamA' if i<12 else 'teamB'} for i in range(21)},
])
def test_fragmented_legacy_rosters_are_blocked_with_reanalysis_route(client,roster):
    raw=json.loads((video.EXAMPLES/'nfl_sf_sea_auto.track.json').read_text())
    raw['roster']=roster
    dest=video.RUNS/'old';dest.mkdir(parents=True)
    (dest/'track.json').write_text(json.dumps(raw))
    response=client.get('/video/clips/old/tracking')
    assert response.status_code==409
    assert response.json()['detail']['reanalyzeUrl']=='/video/clips/old/reanalyze'
    status=video._track_status(str(dest/'track.json'),0,0)
    assert not status['available'] and 'fragmented' in status['problems'][0]


def test_malformed_roster_does_not_crash_library():
    assert video._roster_problems({'roster':[]})
    assert video._roster_problems({'roster':{'p00':None}})


@pytest.mark.parametrize(('query', 'expected'), [
    ('', 'flow'), ('?identity=flow', 'flow'), ('?identity=sam2', 'sam2'),
])
def test_reanalysis_discards_manual_hints_and_uses_selected_tracker(client,monkeypatch,query,expected):
    spec=ClipSpec(name='old',video='unused.mp4',start=0,stop=30,snap_frame=5)
    spec.track.identity_mode='legacy';spec.track.full_roster_frame=3
    spec.track.identity_anchors=[{'playerId':'p01','frame':7,'x':34,'y':12}]
    spec.reviewed_pass={'throwFrame':10,'catchFrame':20}
    spec.register.mode='pinned';spec.register.homography=[[1,0,0],[0,1,0],[0,0,1]]
    spec.save(video.SPEC_DIR)
    seen=[]
    monkeypatch.setattr(video,'_job',lambda kind,**payload: seen.append((kind,payload)) or 'ticket')
    response=client.post('/video/clips/old/reanalyze'+query)
    assert response.status_code==200,response.text
    assert response.json()=={'clip':'old','jobId':'ticket'} and seen==[('run',{'clip':'old'})]
    actual=ClipSpec.load('old',video.SPEC_DIR)
    assert actual.snap_frame is None and actual.register.mode=='auto'
    assert actual.register.homography is None and not actual.reviewed_pass
    assert actual.track.identity_mode==expected and actual.track.max_team_players==11
    assert not actual.track.identity_anchors and actual.track.full_roster_frame is None
    assert actual.track.pre_teams and actual.track.carrier and actual.track.ball_motion


def test_invalid_reanalysis_tracker_leaves_saved_spec_and_queue_unchanged(client,monkeypatch):
    spec=ClipSpec(name='old',video='unused.mp4',start=0,stop=30,snap_frame=5)
    path=spec.save(video.SPEC_DIR)
    before=path.read_bytes()
    monkeypatch.setattr(video,'_job',lambda *a,**kw: pytest.fail('Invalid tracking mode queued'))
    response=client.post('/video/clips/old/reanalyze?identity=legacy')
    assert response.status_code==422
    assert path.read_bytes()==before


def test_desktop_status_on_windows_requires_local_runtime_not_hosted_keys(tmp_path,monkeypatch):
    monkeypatch.setenv('HINDSIGHT_DATA_DIR',str(tmp_path))
    monkeypatch.setattr(desktop.sys,'platform','win32')
    monkeypatch.setattr(desktop,'ollama_models',lambda:None)
    status=desktop.status()
    assert status['backendReady'] and not status['analysisReady']
    assert status['provider']=='ollama' and not status['visionRuntimeReady']
    assert status['runtimeDownloadUrl']=='https://ollama.com/download/windows'


def test_desktop_status_accepts_installed_local_windows_models(tmp_path,monkeypatch):
    monkeypatch.setenv('HINDSIGHT_DATA_DIR',str(tmp_path))
    monkeypatch.setattr(desktop.sys,'platform','win32')
    monkeypatch.setattr(desktop,'ollama_models',lambda:[{'name':'qwen3.5:9b'}])
    monkeypatch.setattr(desktop.shutil,'which',lambda name:'/ffmpeg')
    (tmp_path/'models').mkdir()
    for name in ('yolo11x.pt','sam2.1_t.pt'):(tmp_path/'models'/name).touch()
    assert desktop.status()['analysisReady']


def test_installed_desktop_refuses_foreign_origin_and_host(monkeypatch):
    monkeypatch.setenv("HINDSIGHT_DESKTOP","1")
    with TestClient(app,base_url="http://127.0.0.1:8000") as client:
        assert client.get('/health').status_code==200
        assert client.post('/desktop/setup',headers={"Origin":"https://unrelated.example"}).status_code==403
        assert client.get('/health',headers={"Host":"rebound.example"}).status_code==403
        assert client.get('/health',headers={"Origin":"http://127.0.0.1:8000"}).status_code==200


def test_reanalysis_queues_the_new_spec_instead_of_reusing_an_old_run(client,monkeypatch):
    from threading import Event
    import time
    started,release=Event(),Event();seen=[]
    spec=ClipSpec(name='old',video='unused.mp4',start=0,stop=30)
    spec.register.scan_frames=0
    spec.track.identity_mode='legacy';spec.save(video.SPEC_DIR)
    def render(name,snapshot=None):
        seen.append(snapshot['track']['identity_mode'])
        if len(seen)==1:started.set();assert release.wait(5)
        return {'clip':name,'hasTrack':False}
    monkeypatch.setattr(video,'_render_clip',render)
    try:
        first=client.post('/video/clips/old/run').json()['jobId'];assert started.wait(5)
        second=client.post('/video/clips/old/reanalyze').json()['jobId']
        assert video._load_clip("old").register.scan_frames > 0
        duplicate=client.post('/video/clips/old/reanalyze').json()['jobId']
        third=client.post('/video/clips/old/reanalyze?identity=sam2').json()['jobId']
        assert second!=first and second==duplicate
        assert third not in (first,second)
    finally:release.set()
    deadline=time.monotonic()+5
    while time.monotonic()<deadline and client.get('/video/jobs/'+third).json()['state']!='done':time.sleep(.01)
    assert seen==['legacy','flow','sam2']
    assert all(client.get('/video/jobs/'+jid).json()['state']=='done' for jid in (first,second,third))


def test_bundled_defaults_resolve_without_overriding_absolute_custom_weights(client,tmp_path,monkeypatch):
    from gridiron_tracking import render
    bundle=tmp_path/'resources';models=bundle/'data/models';models.mkdir(parents=True)
    (models/'yolo11x.pt').touch()
    monkeypatch.setattr(video,'REPO_ROOT',bundle)
    monkeypatch.setattr(video,'DATA_ROOT',tmp_path/'user-data')
    seen=[]
    def capture(spec,**kwargs):
        seen.append(spec.detect.weights)
        return SimpleNamespace(track=None,problems=[],stages={},seconds=0)
    monkeypatch.setattr(render,'render',capture)
    spec=ClipSpec(name='one',video='unused.mp4',start=0,stop=30);spec.save(video.SPEC_DIR)
    video._render_clip('one')
    assert seen.pop()==str(models/'yolo11x.pt')
    custom=tmp_path/'custom/yolo11x.pt';custom.parent.mkdir();custom.touch()
    spec.detect.weights=str(custom);spec.save(video.SPEC_DIR)
    video._render_clip('one');assert seen.pop()==str(custom)
