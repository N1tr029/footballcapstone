import io
import json
import numpy as np
import pytest
from gridiron_tracking.storage import atomic_json
from gridiron_tracking.registration import ollama


def test_failed_json_write_preserves_previous_complete_result(tmp_path):
    path=tmp_path/'track.json';atomic_json(path,{'complete':True})
    with pytest.raises(ValueError):atomic_json(path,{'bad':float('nan')})
    assert json.loads(path.read_text())=={'complete':True}
    assert list(tmp_path.iterdir())==[path]


def test_local_ollama_sends_image_and_schema_then_releases_memory(monkeypatch):
    requests=[]
    def open_request(request,timeout):
        requests.append((request.full_url,json.loads(request.data)))
        return io.BytesIO(json.dumps({'message':{'content':'{"ok":true}'},'eval_count':7}).encode())
    monkeypatch.setattr(ollama.urllib.request,'urlopen',open_request)
    monkeypatch.setattr(ollama,'_active',set())
    schema={'type':'object','properties':{'ok':{'type':'boolean'}}}
    result,tokens=ollama.generate_json(np.zeros((30,60,3),np.uint8),'system','prompt',schema,model='ollama:qwen3.5:9b')
    assert json.loads(result)=={'ok':True} and tokens==7
    url,payload=requests[0]
    assert url=='http://127.0.0.1:11434/api/chat'
    assert payload['format']==schema and payload['messages'][1]['images']
    assert not payload['stream'] and payload['options']['temperature']==0
    ollama.release()
    assert requests[1][1]=={'model':'qwen3.5:9b','keep_alive':0}


def test_ollama_cleanup_remembers_truncated_responses_and_failed_unloads(monkeypatch):
    monkeypatch.setattr(ollama,'_active',set())
    def truncated(request,timeout):return io.BytesIO(b'{')
    monkeypatch.setattr(ollama.urllib.request,'urlopen',truncated)
    with pytest.raises(ValueError):ollama.generate_json(np.zeros((2,2,3),np.uint8),'s','p',{},model='ollama:first')
    ollama._active.add('second')
    def fail(request,timeout):raise OSError('temporarily offline')
    monkeypatch.setattr(ollama.urllib.request,'urlopen',fail)
    ollama.release();assert ollama._active=={'first','second'}
    requests=[]
    def done(request,timeout):
        requests.append(json.loads(request.data)['model']);return io.BytesIO(b'{}')
    monkeypatch.setattr(ollama.urllib.request,'urlopen',done)
    ollama.release();assert set(requests)=={'first','second'} and not ollama._active


def test_ollama_reader_and_memory_release_share_the_lifecycle_lock(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from gridiron_tracking.registration import local
    entered,finish,unloaded=Event(),Event(),Event()
    def generate(*args,**kwargs):
        entered.set();assert finish.wait(5);return '{}',1
    monkeypatch.setattr(ollama,'generate_json',generate)
    monkeypatch.setattr(ollama,'release',lambda:unloaded.set())
    with ThreadPoolExecutor(max_workers=2) as pool:
        generation=pool.submit(local.generate_json,None,'s','p',{},model='ollama:qwen3.5:9b')
        assert entered.wait(5)
        cleanup=pool.submit(local.release)
        try:assert not unloaded.wait(.1)
        finally:finish.set()
        assert generation.result(timeout=5)==('{}',1)
        cleanup.result(timeout=5);assert unloaded.is_set()
