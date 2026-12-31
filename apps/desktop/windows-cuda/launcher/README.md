# Local Windows CUDA launcher

The executable starts the lab's Python service from Unity. It discovers the lab root from its own folder. Keep the lab's source, venv, helpers and model files together. If the lab moves, recreate the venv at the new path. The launcher does not need recompilation for path changes.

## Fresh setup

Run in 64-bit PowerShell from a **new** lab folder. Copy the two folders under `apps/desktop/windows-cuda` into it as `cuda` and `launcher`. Put the project checkout under `source` and the Unity player under `Desktop`. Supply the existing local weights in `source/data/models` (yolo11s.pt, yolo11x.pt, sam2.1_t.pt). Place the matching ffmpeg.exe and jersey-ocr.exe in `Desktop/Hindsight_Data/Backend/_internal`. Use a CUDA 13.2 compatible driver.

Setup downloads Python packages. Detection, calibration, number recognition and replay run locally. The portable CPU build can stay in a separate folder.

```powershell
$lab = (Get-Location).Path
$uv = Join-Path (Split-Path $lab) 'uv.exe'
if (!(Test-Path -LiteralPath $uv)) { $uv = (Get-Command uv.exe -ErrorAction Stop).Source }
$cuda = Join-Path $lab 'cuda'
$env:UV_CACHE_DIR = Join-Path $cuda 'uv-cache'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $cuda 'py'
$env:UV_HTTP_TIMEOUT = '600'
$python = Join-Path $cuda 'venv\Scripts\python.exe'
& $uv venv --managed-python --python 3.11.18 "$cuda\venv"
& $uv pip install --python $python 'torch==2.16.0+cu132' 'torchvision==0.29.2+cu132' --index-url https://download.pytorch.org/whl/cu132
& $uv pip install --python $python -r "$cuda\deps.txt"
& $uv pip check --python $python
& $python "$lab\launcher\seed_bytecode.py"
& $python "$lab\launcher\seed_bytecode.py" --check
```

The seed command imports the local service modules with devices hidden. It writes bytecode under `cuda/bytecode` without starting a service, opening footage, loading model weights or running inference. The second command reads that cache. Reseed after moving the lab, changing Python, or updating source and packages. Normal launches keep Python bytecode read-only and recompile any stale modules in memory.

The launcher sets Python's module search path to the lab's current API, tracking and counterfactual packages. A development venv may also contain editable working copies under cuda/source. Runtime imports prefer the lab's source tree.

## Compile and deploy

Use a separate test player and a fresh destination. The copy below stops if a backend already exists there.

```powershell
$exe = Join-Path $lab 'launcher\HindsightBackend.exe'
$dest = Join-Path $lab 'Desktop\Hindsight_Data\Backend\HindsightBackend.exe'
& "$env:windir\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /target:exe /platform:x64 /reference:System.Web.Extensions.dll /optimize+ "/out:$exe" "$lab\launcher\HindsightBackend.cs"
if ($LASTEXITCODE) { throw 'Launcher compilation failed' }
[IO.File]::Copy($exe, $dest, $false)
$default = Join-Path $env:USERPROFILE 'AppData\LocalLow\Hindsight\Hindsight'
& $dest --launcher-check --data-dir $default --log-file "$default\backend.log" --port 8000
& $dest --help
```

Both checks exit without starting a service. The launcher maps Unity's default backend directory and backend.log to `Library` under the lab. Explicit alternate paths and the requested port pass through unchanged. Unity's own annotations, preferences and player logs remain under Unity's control. Check that the target port is free before launching Unity, since the player may attach to an already running service.

The wrapper sets HINDSIGHT_CUDA=1, directs helper lookups to the sibling _internal folder, and keeps model caches and temporary files beneath cuda. A Windows job object ties Python and its helper processes to the launcher's lifetime. There is no PowerShell runtime dependency.

## Verify the desktop player

Use Unity's `-force-gfx-direct` option for this Windows profile, including after the roster and decoder reuse update. The default threaded renderer intermittently crashed in UnityPlayer.dll when rapidly reopening a shot after split view. Direct rendering passed repeated clean uploads on the RTX 5060. This flag controls Unity's rendering thread. Detection still runs on CUDA.

For a local launch with a separate service port and the detailed player models, put the matching `Varsity.bytes` and `Folds.bytes` under `Desktop/Player Detail`. Use a free port and leave the CPU installation intact.

```powershell
& "$lab\Desktop\Hindsight.exe" -force-gfx-direct -hindsightPort 8132 -hindsightAthlete "$lab\Desktop\Player Detail"
```

Check the service log for the adapter name, CUDA device and `torch.float16`. For timing, start from an empty test library. Record the time to first film, replay and synchronized split separately from service startup. After the split appears, reopen the same original, scrub to the snap and return to 3D. Check the formation direction, then try Draw and Undo.

## Optional local vision

Only the normal Unity backend invocation qualifies for automatic vision startup. It must supply the exact default data and backend.log paths plus a valid port. Custom paths, help, checks and unknown options skip it. A listener on port 11434 is left alone. The wrapper checks for a listener both before validation and immediately before starting the process.

At the original installation path, the launcher checks the sibling `%LOCALAPPDATA%\Hindsight\vision-9b` folder. It verifies that the installed Ollama executable matches the SHA-256 of the locally verified Ollama Inc. signed binary. It also checks the Qwen 3.5 9B manifest, model, projector and all declared blob sizes. It starts only `runtime\ollama.exe serve` in a hidden child process with loopback binding, cloud disabled, one loaded model and one request slot. Model files stay in the sibling models directory. User and app data are redirected to its private profile. A missing or changed dependency skips optional startup. There is no automatic download.

After updating Ollama, verify the new publisher signature and update the binary pin in HindsightBackend.cs before rebuilding the wrapper. Other running services are outside its job object.
