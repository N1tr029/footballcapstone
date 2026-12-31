#!/bin/bash
set -euo pipefail
repo_dir="$(cd "$(dirname "$0")" && pwd)"
cd "$repo_dir"
mkdir -p runs/demo
if [[ ! -x .venv/bin/python ]]; then
  echo "Python environment missing. Follow docs/running-the-demo.md."
  exit 1
fi
if ! curl --fail --silent http://127.0.0.1:8000/health >/dev/null; then
  .venv/bin/python - <<'PY'
import subprocess
import sys
from pathlib import Path

with Path("runs/demo/api.log").open("ab") as log:
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--app-dir", "apps/api",
         "--host", "127.0.0.1", "--port", "8000"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
    )
Path("runs/demo/api.pid").write_text(str(process.pid) + "\n")
PY
  api_pid="$(cat runs/demo/api.pid)"
  for attempt in {1..60}; do
    if curl --fail --silent http://127.0.0.1:8000/health >/dev/null; then break; fi
    if ! kill -0 "$api_pid" 2>/dev/null; then cat runs/demo/api.log; exit 1; fi
    sleep 1
  done
fi
if ! curl --fail --silent http://127.0.0.1:8000/health >/dev/null; then
  echo "The API did not start. See runs/demo/api.log."
  exit 1
fi
if ! curl --fail --silent http://127.0.0.1:8000/video/examples >/dev/null || \
   ! curl --fail --silent http://127.0.0.1:8000/receiver-whatif >/dev/null; then
  echo "Port 8000 is serving a different or older backend. Stop that server before launching this demo."
  exit 1
fi
if [[ "${1:-}" == "--api-only" ]]; then
  echo "Review desk: http://127.0.0.1:8000/demo"
  exit 0
fi
open "http://127.0.0.1:8000/demo"
desktop="$repo_dir/runs/demo/Hindsight Desktop.app"
for candidate in "$repo_dir/runs/varsity-desktop/Hindsight Desktop.app" \
                 "$repo_dir/runs/varsity-desktop/behind-offense/Hindsight Desktop.app"; do
  if [[ -x "$candidate/Contents/MacOS/Hindsight" && "$candidate" -nt "$desktop" ]]; then
    desktop="$candidate"
  fi
done
if [[ -d "$desktop" ]]; then
  detail="$repo_dir/packages/replay-engine/hindsight/PlayerDetail"
  if [[ "$desktop" == "$repo_dir/runs/varsity-desktop/behind-offense/Hindsight Desktop.app" &&
        -f "$detail/Varsity.bytes" && -f "$detail/Folds.bytes" ]]; then
    open "$desktop" --args -hindsightAthlete "$detail"
  else
    open "$desktop"
  fi
else
  echo "Browser review desk opened. Unity opens too; activate its license before the first build."
  open -a '/Applications/Unity/Hub/Editor/6000.6.3f1/Unity.app' \
    --args -projectPath "$repo_dir/packages/replay-engine/hindsight"
fi
echo "Hindsight API: http://127.0.0.1:8000/docs"
echo "The API stays running after this window closes. Logs: runs/demo/api.log."
