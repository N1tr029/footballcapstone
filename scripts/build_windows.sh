#!/bin/bash
set -euo pipefail
repo_dir="$(cd "$(dirname "$0")/.." && pwd)"
editor_path="${UNITY_EDITOR:-/Applications/Unity/Hub/Editor/6000.6.3f1/Unity.app/Contents/MacOS/Unity}"
mkdir -p "$repo_dir/runs/demo/Windows"
export HINDSIGHT_BUILD_PATH="${HINDSIGHT_BUILD_PATH:-$repo_dir/runs/demo/Windows/Hindsight.exe}"
"$editor_path" -batchmode -quit -buildTarget Win64 -projectPath "$repo_dir/packages/replay-engine/hindsight" \
  -executeMethod Hindsight.EditorTools.DemoBuild.BuildWindows -logFile "$repo_dir/runs/demo/unity-windows-build.log"
echo "Built $HINDSIGHT_BUILD_PATH"
