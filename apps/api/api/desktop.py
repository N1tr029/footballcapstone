"""Local application readiness and managed, resumable model setup."""
from __future__ import annotations
import json
import os
from pathlib import Path
import platform
import shutil
import sys
import urllib.request

from fastapi import APIRouter
from .store import REPO_ROOT

router=APIRouter(prefix="/desktop",tags=["desktop"])
VERSION="0.2.0-preview"


def models_dir():
    return Path(os.environ.get("HINDSIGHT_DATA_DIR") or REPO_ROOT/'data')/'models'


def local_model():
    from gridiron_tracking.config import load_env
    from gridiron_tracking.registration.local import DEFAULT_MODEL,existing_model_path
    if not getattr(sys,'frozen',False):load_env()
    model=(os.environ.get('FOOTBALL_VISION_MODEL') or '').removeprefix('mlx:')
    for candidate in (model,DEFAULT_MODEL,str(models_dir()/'Qwen3.5-9B-4bit'),
        str(Path.home()/'Library/Caches/csa-grader/training-models/Qwen3.5-9B-4bit')):
        path=existing_model_path(candidate) if candidate else None
        if path and (path/'config.json').is_file() and any(path.glob('*.safetensors')):return path
    return None


def ollama_models():
    try:
        with urllib.request.urlopen('http://127.0.0.1:11434/api/tags',timeout=2) as response:
            return json.load(response).get('models',[])
    except (OSError,ValueError):return None


@router.get('/status')
def status():
    apple=sys.platform=='darwin' and platform.machine().lower() in ('arm64','aarch64')
    root=models_dir();root.mkdir(parents=True,exist_ok=True)
    vision_path=local_model() if apple else None
    if vision_path:
        os.environ['FOOTBALL_LOCAL_MODELS_DIR']=str(vision_path.parent)
        if not os.environ.get('FOOTBALL_VISION_MODEL') or os.environ['FOOTBALL_VISION_MODEL'].startswith('mlx:'):
            os.environ['FOOTBALL_VISION_MODEL']='mlx:'+str(vision_path)
    tags=None if apple else ollama_models()
    vision=vision_path is not None if apple else any(m.get('name')=='qwen3.5:9b' for m in (tags or []))
    runtime=True if apple else tags is not None
    def available(name):return (root/name).is_file() or (REPO_ROOT/'data/models'/name).is_file() or (REPO_ROOT/name).is_file()
    detector=available('yolo11x.pt');identity=available('sam2.1_t.pt')
    ffmpeg=shutil.which('ffmpeg') is not None
    # Automatic uploads use optical flow. Only the optional SAM 2 pass needs its weights.
    ready=vision and detector and ffmpeg
    return {'version':VERSION,'backendReady':True,'analysisReady':ready,'visionReady':vision,
            'visionRuntimeReady':runtime,'detectorReady':detector,'identityReady':identity,'videoReady':ffmpeg,
            'provider':'mlx' if apple else 'ollama','freeBytes':shutil.disk_usage(root).free,
            'setupMessage':'Local video analysis is ready.' if ready else
                'Install Ollama to run the local vision model.' if not runtime else
                'Download the local analysis models to analyze uploaded footage.',
            'runtimeDownloadUrl':'https://ollama.com/download/windows' if sys.platform=='win32' else 'https://ollama.com/download'}


@router.post('/setup')
def setup():
    from .video import video_jobs
    return {'jobId':video_jobs().enqueue('setup',{})}


def setup_models(progress):
    from gridiron_tracking.registration.local import DEFAULT_MODEL,MODEL_FILES
    root=models_dir();root.mkdir(parents=True,exist_ok=True)
    apple=sys.platform=='darwin' and platform.machine().lower() in ('arm64','aarch64')
    if apple:
        existing=local_model()
        if existing is None:
            if shutil.disk_usage(root).free<10*1024**3:raise ValueError('Free at least 10 GB before downloading the vision model.')
            progress('setup','Downloading local Qwen vision weights (about 6 GB). This download can resume.')
            from huggingface_hub import snapshot_download
            existing=Path(snapshot_download(DEFAULT_MODEL,local_dir=root/'Qwen3.5-9B-4bit',allow_patterns=MODEL_FILES))
        os.environ['FOOTBALL_LOCAL_MODELS_DIR']=str(existing.parent)
        os.environ['FOOTBALL_VISION_MODEL']='mlx:'+str(existing)
    else:
        if ollama_models() is None:raise ValueError('Install and open Ollama, then select Set up analysis again.')
        progress('setup','Downloading local Qwen vision weights. This download can resume.')
        request=urllib.request.Request('http://127.0.0.1:11434/api/pull',data=json.dumps({'model':'qwen3.5:9b','stream':True}).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=600) as response:
            for line in response:
                row=json.loads(line)
                if row.get('error'):raise RuntimeError(row['error'])
                total=row.get('total',0);done=row.get('completed',0)
                progress('setup',f"Downloading Qwen: {done/total:.0%}" if total else row.get('status','Preparing local vision'))
        os.environ['FOOTBALL_VISION_MODEL']='ollama:qwen3.5:9b'
    from ultralytics.utils.downloads import attempt_download_asset
    for name in ('yolo11x.pt','sam2.1_t.pt'):
        progress('setup','Preparing player detection' if name.startswith('yolo') else 'Preparing identity recovery')
        existing=next((p for p in (root/name,REPO_ROOT/'data/models'/name,REPO_ROOT/name) if p.is_file()),None)
        if existing is None:attempt_download_asset(str(root/name))
    progress('done','Local analysis models are ready.')
    return status()
