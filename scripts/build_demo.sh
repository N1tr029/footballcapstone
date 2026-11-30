#!/bin/bash
set -euo pipefail
repo_dir="$(cd "$(dirname "$0")/.." && pwd)"
project_dir="$repo_dir/packages/replay-engine/hindsight"
editor_path="${UNITY_EDITOR:-/Applications/Unity/Hub/Editor/6000.6.3f1/Unity.app/Contents/MacOS/Unity}"
if [[ ! -x "$editor_path" ]]; then
  echo "Unity 6000.6.3f1 is required. Install it in Unity Hub, or set UNITY_EDITOR."
  exit 1
fi
plugin_dir="$project_dir/Assets/Plugins/macOS/HindsightFilePicker.bundle/Contents"
mkdir -p "$plugin_dir/MacOS" "$repo_dir/runs/demo"
xcrun clang -arch arm64 -arch x86_64 -bundle -framework Cocoa -framework UniformTypeIdentifiers \
  "$project_dir/Native/FilePicker.m" -o "$plugin_dir/MacOS/HindsightFilePicker"
cat > "$plugin_dir/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>HindsightFilePicker</string>
<key>CFBundleIdentifier</key><string>edu.hindsight.filepicker</string>
<key>CFBundlePackageType</key><string>BNDL</string>
</dict></plist>
PLIST
codesign --force --sign - "$project_dir/Assets/Plugins/macOS/HindsightFilePicker.bundle"
export HINDSIGHT_BUILD_PATH="${HINDSIGHT_BUILD_PATH:-$repo_dir/runs/demo/Hindsight Desktop.app}"
"$editor_path" -batchmode -quit -projectPath "$project_dir" \
  -executeMethod Hindsight.EditorTools.DemoBuild.BuildMac \
  -logFile "$repo_dir/runs/demo/unity-build.log"
echo "Built $HINDSIGHT_BUILD_PATH"
