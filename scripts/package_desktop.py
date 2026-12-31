"""Bundle the local analysis service into an already-built Mac or Windows app.

Usage: .venv/bin/python scripts/package_desktop.py "runs/demo/Hindsight Desktop.app"
Build on each target OS; PyInstaller does not cross-compile Python extensions.
"""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('app',type=Path);args=parser.parse_args()
    app=args.app.resolve()
    if sys.platform=='darwin':
        target=app/'Contents/Resources/Backend'
        ocr=ROOT/'runs/demo/jersey-ocr';ocr.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['xcrun','swiftc','-O',str(ROOT/'packages/tracking/gridiron_tracking/ocr/JerseyOCR.swift'),'-o',str(ocr)],check=True)
    elif sys.platform=='win32':
        target=app.parent/(app.stem+'_Data')/'Backend'
        ocr=ROOT/'runs/demo/jersey-ocr.exe'
        ocr.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',
                        str(ROOT/'apps/desktop/ocr-windows/build.ps1'),'-OutputPath',str(ocr)],check=True)
    else:raise SystemExit('Build the desktop service on macOS or Windows.')
    if not app.exists():raise SystemExit(f'Build the Unity application first: {app}')
    work=ROOT/'runs/packaging'
    subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--workpath',str(work/'work'),'--distpath',str(work/'dist'),str(ROOT/'apps/desktop/backend.spec')],cwd=ROOT,check=True)
    source=work/'dist/HindsightBackend'
    if sys.platform=='win32':
        # A standalone .NET executable uses the installed Windows runtime.
        # Keep it intact instead of resolving its system dependencies as Python DLLs.
        shutil.copy2(ocr,source/'_internal'/ocr.name)
    if target.exists():shutil.rmtree(target) # generated backend only
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.move(str(source),target)
    if sys.platform=='darwin':subprocess.run(['codesign','--force','--deep','--sign','-',str(app)],check=True)
    print(f'Packaged local analysis: {target}')

if __name__=='__main__':main()
