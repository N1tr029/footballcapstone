"""Precompile the local service's import path. No film, model or service is opened."""
import os
from pathlib import Path
import subprocess
import sys
import time

lab = Path(__file__).resolve().parents[1]
cuda = lab / "cuda"
source = lab / "source"
cache = cuda / "bytecode"

def seed():
    env = os.environ.copy()
    env.pop("PYTHONHOME", None)
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    env.update(
        PYTHONPYCACHEPREFIX=str(cache),
        PYTHONPATH=os.pathsep.join(str(source / x) for x in
                                    ("apps/api", "packages/tracking", "packages/counterfactual")),
        PYTHONNOUSERSITE="1", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
        HINDSIGHT_CUDA="1", HINDSIGHT_DESKTOP="1", HINDSIGHT_RESOURCE_ROOT=str(source),
        HINDSIGHT_DATA_DIR=str(cuda / "seed-data"), CUDA_VISIBLE_DEVICES="-1",
        YOLO_OFFLINE="true", YOLO_AUTOINSTALL="false", ULTRALYTICS_OFFLINE="true",
        YOLO_CONFIG_DIR=str(cuda / "ultralytics"), TORCH_HOME=str(cuda / "torch"),
        MPLCONFIGDIR=str(cuda / "mpl"), XDG_CACHE_HOME=str(cuda / "cache"),
        TEMP=str(cuda / "tmp"), TMP=str(cuda / "tmp"))
    if "--check" in sys.argv:
        env["PYTHONDONTWRITEBYTECODE"]="1"
    for folder in ("seed-data", "tmp", "bytecode"):
        (cuda / folder).mkdir(exist_ok=True)
    child = cuda / "venv/Scripts/python.exe"
    subprocess.run([str(child), str(Path(__file__).resolve()), "--import-only"],
                   cwd=cuda / "seed-data", env=env, check=True)

def preload():
    if not sys.pycache_prefix or Path(sys.pycache_prefix).resolve() != cache.resolve():
        raise RuntimeError("Missing private bytecode prefix")
    started=time.perf_counter()
    import cv2
    import uvicorn
    from api.main import app
    api=time.perf_counter()
    from gridiron_tracking.detect.yolo import service_model
    from ultralytics import YOLO
    models=time.perf_counter()
    import torch
    import torchvision
    from gridiron_tracking.render import _detect
    elapsed=time.perf_counter()
    print("API %.3f s, detector imports %.3f s, remaining tracking imports %.3f s, total %.3f s"
          % (api-started, models-api, elapsed-models, elapsed-started))

if __name__ == "__main__":
    if "--import-only" in sys.argv:
        preload()
    else:
        seed()
