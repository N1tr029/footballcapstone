# Build a portable local service. Never collect .env, uploaded footage or Qwen weights.
from pathlib import Path
import shutil
import os
import sys
from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs, copy_metadata

root=Path(SPECPATH).resolve().parents[1]
resources=[]
for relative in ('apps/api/api/web','docs/examples',
    'packages/replay-engine/hindsight/Assets/StreamingAssets/plays',
    'packages/counterfactual/reports','packages/counterfactual/models'):
    directory=root/relative
    for path in directory.rglob('*'):
        if path.is_file() and not path.name.endswith('.meta') and '__pycache__' not in path.parts:
            resources.append((str(path),str(Path('resources')/path.parent.relative_to(root))))
for relative in ('packages/counterfactual/decision_engine.py','packages/tracking/models/carrier.joblib'):
    path=root/relative
    resources.append((str(path),str(Path('resources')/path.parent.relative_to(root))))
for path in (root/'yolo11x.pt',root/'yolo11s.pt',root/'data/models/sam2.1_t.pt'):
    if path.is_file():resources.append((str(path),'resources/data/models'))

datas=resources;binaries=[];hidden=[]
packages=['ultralytics','gridiron_tracking','gridiron_counterfactual','sklearn','uvicorn']
if sys.platform=='darwin':packages+=['mlx','mlx_vlm','mlx_lm','llguidance','transformers','tokenizers']
for name in packages:
    data,binary,imports=collect_all(name)
    datas+=data;binaries+=binary;hidden+=imports
# TorchVision 0.29 renamed its dynamically loaded operators to _C_stable/image_stable.
# Older PyInstaller hooks only look for _C; preserve either version's native libraries.
binaries+=collect_dynamic_libs('torchvision',search_patterns=['*.so','*.pyd','*.dll','*.dylib'])
metadata=['fastapi','pydantic','python-multipart']
if sys.platform=='darwin':metadata.append('huggingface-hub')
for name in metadata:
    datas+=copy_metadata(name)
ffmpeg=os.environ.get('HINDSIGHT_FFMPEG_EXE') or shutil.which('ffmpeg')
if not ffmpeg:raise RuntimeError('Install FFmpeg before packaging the video service.')
binaries.append((ffmpeg,'.'))
ocr=root/'runs/demo/jersey-ocr'
if sys.platform=='darwin' and ocr.is_file():binaries.append((str(ocr),'.'))
a=Analysis([str(root/'apps/desktop/backend.py')],pathex=[str(root/'apps/api'),str(root/'packages/tracking'),str(root/'packages/counterfactual')],
    binaries=binaries,datas=datas,hiddenimports=hidden,
    excludes=['pytest','IPython','notebook','tkinter','tensorflow','jax','google.genai','anthropic','openai','trimesh'],
    noarchive=False)
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='HindsightBackend',debug=False,strip=False,upx=False,
    console=True,argv_emulation=False)
coll=COLLECT(exe,a.binaries,a.datas,strip=False,upx=False,name='HindsightBackend')
