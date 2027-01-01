"""Packaged local service entry point; source works without a repository shell."""
from __future__ import annotations
import argparse
import os
from pathlib import Path
import platform
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--data-dir',type=Path,required=True)
    parser.add_argument('--port',type=int,default=8000)
    parser.add_argument('--log-file',type=Path)
    parser.add_argument('--check-inference',action='store_true')
    args=parser.parse_args()
    if args.log_file:
        args.log_file.parent.mkdir(parents=True,exist_ok=True)
        sys.stdout=sys.stderr=args.log_file.open('a',encoding='utf-8',buffering=1)
    root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[2]))
    resources=root/'resources' if getattr(sys,'frozen',False) else root
    args.data_dir=args.data_dir.expanduser().resolve();args.data_dir.mkdir(parents=True,exist_ok=True)
    os.environ['HINDSIGHT_RESOURCE_ROOT']=str(resources)
    os.environ['HINDSIGHT_DESKTOP']='1'
    if sys.platform == "darwin":
        os.environ.setdefault("HINDSIGHT_PREWARM_MPS", "1")
    os.environ['YOLO_OFFLINE']='true'
    os.environ['YOLO_AUTOINSTALL']='false'
    os.environ['HINDSIGHT_DATA_DIR']=str(args.data_dir)
    os.environ['FOOTBALL_MODEL_CACHE']=str(args.data_dir/'models/hub')
    os.environ.setdefault('FOOTBALL_LOCAL_MODELS_DIR',str(args.data_dir/'models'))
    if sys.platform!='darwin':os.environ.setdefault('FOOTBALL_VISION_MODEL','ollama:qwen3.5:9b')
    ocr=root/('jersey-ocr.exe' if sys.platform=='win32' else 'jersey-ocr')
    if ocr.is_file():os.environ['HINDSIGHT_JERSEY_OCR']=str(ocr)
    os.environ['PATH']=os.pathsep.join([str(root),str(Path(sys.executable).parent),os.environ.get('PATH','')])
    for package in ('apps/api','packages/tracking','packages/counterfactual'):
        sys.path.insert(0,str(resources/package))
    os.chdir(args.data_dir)
    if args.check_inference:
        import numpy as np
        import torch
        from torchvision.ops import nms
        from ultralytics import YOLO
        assert nms(torch.tensor([[0.,0.,1.,1.]]),torch.tensor([1.]),.5).tolist()==[0]
        detector=YOLO(str(resources/'data/models/yolo11x.pt'))
        detector.predict(np.zeros((64,64,3),dtype=np.uint8),imgsz=64,device='cpu',verbose=False)
        print('Bundled detector inference passed.')
        return
    # Limit nested parallelism under Unity. The decoder, camera, detector
    # and foreground film player already have independent work to run.
    cuda = os.name == "nt" and os.getenv("HINDSIGHT_CUDA") == "1"
    if cuda:
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
        os.environ.setdefault("HINDSIGHT_CAMERA_TAIL", "1")
        # Keep GPU submission responsive during CPU analysis.
        sys.setswitchinterval(.0005)
        # The imported inference stack has a large, long-lived Python graph.
        # Avoid repeatedly scanning it while allocating short-lived boxes.
        import gc
        gc.set_threshold(6000, 15, 15)
    import cv2
    cv2.setNumThreads(1 if cuda else min(2, cv2.getNumThreads()))
    import uvicorn
    from api.main import app
    # Import the local inference runtime while Unity opens the library. The
    # import lock also covers the case where a user selects film immediately.
    # Both GPU profiles prime the predictor on blank pixels.
    import threading
    def load_detector():
        try:
            if cuda:
                if os.getenv("HINDSIGHT_CPU_WORKERS", "1") != "0":
                    try:
                        from gridiron_tracking import frame_workers
                        frame_workers.start()
                    except Exception as exc:
                        print(f"Using in-process frame analysis: {exc}", file=sys.stderr)
                # Keep imports out of the first job. No footage is opened here.
                import scipy.signal
                if (resources / "packages/tracking/models/carrier.joblib").is_file():
                    from sklearn.ensemble import HistGradientBoostingClassifier
                from gridiron_tracking import auto_identity, render, shots, video_play
            from gridiron_tracking.detect.yolo import service_model
            service_model(resources / "data/models/yolo11s.pt")
            if cuda:
                cv2.setNumThreads(2)
                gc.collect()
        except Exception as exc:
            print(f"Detector preload unavailable: {exc}", file=sys.stderr)
    if (resources / "data/models/yolo11s.pt").is_file():
        threading.Thread(target=load_detector, name="hindsight-import", daemon=True).start()
    uvicorn.run(app,host='127.0.0.1',port=args.port,workers=1,log_level='info')


if __name__=='__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
