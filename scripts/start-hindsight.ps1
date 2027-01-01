# Local Windows launcher. No activation or credentials are required.
param([ValidateRange(1024,65535)][int]$Port=8765, [switch]$SetupOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$homeDir = Join-Path $env:LOCALAPPDATA 'Hindsight'
$venv = Join-Path $homeDir 'api-venv'
$python = Join-Path $venv 'Scripts\python.exe'
$uv = Join-Path $homeDir 'uv.exe'
if (!(Test-Path -LiteralPath $uv)) {
    $tool = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$tool) { throw 'Install uv from https://docs.astral.sh/uv/ and run this command again.' }
    $uv = $tool.Source
}
New-Item -ItemType Directory -Path $homeDir -Force | Out-Null
if (!(Test-Path -LiteralPath $python)) {
    & $uv venv --python 3.11 $venv
    if ($LASTEXITCODE) { throw 'Could not prepare Python 3.11.' }
}
& $uv pip install --python $python -r (Join-Path $root 'apps\api\requirements-workspace.txt')
if ($LASTEXITCODE) { throw 'Could not install Hindsight dependencies.' }
if (!$env:HINDSIGHT_YOLOX_MODEL) {
    $env:HINDSIGHT_YOLOX_MODEL = Join-Path $homeDir 'object_detection_yolox_2022nov.onnx'
    if (!(Test-Path -LiteralPath $env:HINDSIGHT_YOLOX_MODEL)) {
        $url = 'https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx'
        $expected = 'C5C2D13E59AE883E6AF3B45DAEA64AF4833A4951C92D116EC270D9DDBE998063'
        $partial = Join-Path $homeDir ("detector-$PID.partial")
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $partial
            if ((Get-FileHash -Algorithm SHA256 -LiteralPath $partial).Hash -ne $expected) {
                throw 'Detector download failed the integrity check.'
            }
            Move-Item -LiteralPath $partial -Destination $env:HINDSIGHT_YOLOX_MODEL
        } finally {
            if (Test-Path -LiteralPath $partial) { Remove-Item -LiteralPath $partial }
        }
    }
}
if (!(Test-Path -LiteralPath $env:HINDSIGHT_YOLOX_MODEL -PathType Leaf)) { throw 'HINDSIGHT_YOLOX_MODEL points to a missing file.' }
if ($SetupOnly) { return }
$env:OMP_NUM_THREADS = '2'
$env:PYTHONUTF8 = '1'
Write-Host "Open http://127.0.0.1:$Port/ in your browser. Press Ctrl+C here to stop the local server."
& $python -m uvicorn api.main:app --app-dir (Join-Path $root 'apps\api') --host 127.0.0.1 --port $Port
