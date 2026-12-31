#!/bin/bash
# Build an isolated Mac test player and exercise two angles without a running API.
set -euo pipefail
cd "$(dirname "$0")/.."
desktop="${1:-runs/demo/Hindsight Desktop.app}"
libs="$desktop/Contents/Resources/Backend/_internal"
export RECORDING="$PWD/data/clips/yt/nfl_sf_sea.mp4"
test -x "$libs/ffmpeg" && test -f "$RECORDING" || { echo "Provide a packaged desktop app and the SF broadcast."; exit 1; }
.venv/bin/python - <<'PY'
import hashlib, json, os
from pathlib import Path
entry = next(item for item in json.loads(Path("docs/calibration/film-set.json").read_text()) if item["id"] == "sf-full")
with open(os.environ["RECORDING"], "rb") as source:
    if hashlib.file_digest(source, "sha256").hexdigest() != entry["sha256"]:
        raise SystemExit("The teaching rep frame numbers require the pinned SF recording.")
PY
mkdir -p runs
export MEETING_CHECK
MEETING_CHECK="$(mktemp -d "$PWD/runs/meeting-check.XXXXXXXX")"
echo "Meeting check in $MEETING_CHECK"
# The replay at field level follows the wide broadcast shot. Preserve its slow motion.
"$libs/ffmpeg" -nostdin -hide_banner -loglevel error -i "$RECORDING" \
  -vf "trim=start_frame=3150:end_frame=3660,setpts=PTS-STARTPTS,scale=1280:-2" \
  -c:v libx264 -threads 2 -preset veryfast -an "$MEETING_CHECK/angleB.mp4"
app="$MEETING_CHECK/Meeting.app"
HINDSIGHT_TEST_MEETINGS=1 HINDSIGHT_BUILD_PATH="$app" bash scripts/build_demo.sh
dest="$app/Contents/Resources/Backend/_internal"
mkdir -p "$dest"
cp -cp "$libs/ffmpeg" "$libs/"*.dylib "$dest/"
"$dest/ffmpeg" -version >/dev/null
codesign --force --sign - "$app"
for step in create restore reopen; do
  log="$MEETING_CHECK/$step.log"
  MEETING_STEP="$step" "$app/Contents/MacOS/Hindsight" -screen-width 1280 -screen-height 800 \
    -screen-fullscreen 0 -logFile "$log" || { grep -F '[Meeting]' "$log" || tail "$log"; exit 1; }
  grep -F '[Meeting]' "$log"
  grep -qF '[Meeting] DONE' "$log"
done
