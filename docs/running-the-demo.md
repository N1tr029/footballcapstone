# Run Hindsight locally

## Film review

The current Unity player opens **My videos**. Choose **+ Add video** to
review the original while tracking runs. Open the reconstructed clip when ready
for synchronized film and 3D. See [film review and controls](film-review.md).
On the local Apple Silicon workstation, use
`runs/varsity-desktop/Open film library.command` to open the eleven-upload review
library on its own loopback port. The launcher selects the updated athlete models.
Use **Hindsight Enhanced.command** under `runs/varsity-desktop/behind-offense`
for the default library. Quit other copies using the default port before
opening that library. See [scoreboard and defensive reads](film-review.md#review-the-game-situation).
The previous desktop build remains at `runs/situation-film/Hindsight Desktop.app`.
For the earlier standalone Windows build, extract the entire local `runs/varsity-desktop/Hindsight-Behind-Offense-Windows-x64.zip`
and open `Hindsight Desktop/Hindsight.exe`. Keep the adjacent data folder with the executable.
These local builds are separate from the published November preview.
For the revised face, helmet and uniform, open **Hindsight Enhanced.cmd**
in the extracted Windows folder. The
direct executable keeps the original athlete available for comparison.
Both versions include the same camera controls.
The [situational review check](film-situations.md) covers fresh uploads,
the earlier saved film set and manual fallback.

On the configured RTX workstation use **Hindsight RTX**. Its local CUDA
service uses a separate library. Keep `-force-gfx-direct` on the Windows
shortcut. Rapidly reopening a shot in the default threaded renderer can
crash Unity. Detection still uses the GPU. See the
[Windows launcher notes](../apps/desktop/windows-cuda/launcher/README.md).

For short uploads, the desktop can reuse the decoded frames while it
checks for cuts. A provisional field and detector pass can start during
that scan. It is used only if the final shot window and configuration
match. Longer recordings and memory-constrained jobs keep the streaming
decoder. Set `HINDSIGHT_SCAN_OVERLAP=0` to disable the provisional pass.
Use `HINDSIGHT_SERIAL_TRACKING=1` to diagnose concurrency problems.
The optional `FOOTBALL_FRAME_CACHE_MB` setting bounds decoded pixels.

Compare **Replay ready** and **Split view** against the film duration
from a fresh upload. Record service startup separately. The first visible
film frame only measures playback latency. Check player matches against
annotated film, since a field map on every frame says nothing about how
many players were observed. Blank uniforms indicate unconfirmed numbers.
The ball can move between visible sightings using an estimated path.
That path alone cannot establish a completion.

To repeat the local film set in one warm app, point `HINDSIGHT_BENCHMARK_ATHLETE`
at the athlete folder and run
`python -m scripts.benchmark_desktop_queue <application> <new-output-folder>`.
The harness checks the upload hashes and saves the job ledger, timings and
per-shot screenshots together. A failed shot leaves its recording marked
unverified even when the other plays opened.

For a separate throw check, set `HINDSIGHT_INSPECT_THROW` to an existing clip
name and `HINDSIGHT_CHECK_SHOTS` to an empty output directory. Start the
player with `-hindsightBenchmark <local-service-port> <original-film>` against
the library containing that clip. Set `HINDSIGHT_THROW_PROFILE=1` to capture
the throwing side. This check reopens the clip and samples 91 poses at 60 Hz,
including release at sample 60. Clear the inspection variables before timing
a fresh upload. The sample rate describes the capture, not rendering speed.

For a movement check use the same saved-clip setup and add
`HINDSIGHT_INSPECT_MOVEMENT=line` for a wide view centered near the
snapper. A numeric roster `nflId` selects a closer view of one athlete.
Use the detailed rig. The capture starts at the snap and lasts up to
3.6 seconds, sampling at 60 Hz. Compare the numbered pictures with
`movement.csv` to inspect heading changes, estimated samples, shoe height
and which players are paired. The movement columns are blend controls
that may overlap. Player IDs and blocking pairs can differ by upload.

The earlier build at `runs/demo/Hindsight Desktop.app` is described in the
[instant review report](instant-review.md). The archive
`runs/demo/Hindsight-Review-Mac-AppleSilicon.zip` is an earlier build. The
November preview below predates this layout and the concurrent tracker.

## Packaged desktop preview

Download the [Suggested play preview for Mac and Windows](https://github.com/N1tr029/footballcapstone/releases/tag/v0.2.0-preview.20261130.3).

The built previews are `runs/demo/Hindsight-Mac-AppleSilicon-preview.zip` and
`runs/demo/Hindsight-Windows-x64-preview.zip`. Extract the complete archive before opening.
The Mac application is `runs/demo/Hindsight Desktop.app` (Apple Silicon). Open it
normally: its bundled backend starts on localhost without a repository terminal.
The app has two sections: **Data** for dataset games/plays and **Video uploads** for
uploaded files and their clips. It starts in Video uploads. The current-selection card
always shows the game or video and its play/clip; opening a model alternative retains
that identity. **Settings & help** contains model setup and an explicit example-video action.

The native **Camera view** panel opens **Behind offense** above the backfield.
Use the arrows to slide or change height, **Swap angle** to look from behind the
defense and **Behind offense** again to reset. **Overhead**, **Sideline**,
**Player POV** and **Follow player** remain available. The player picker appears
in the latter two views.
**Show suggested play** reviews the selected play; **Back to original play** returns to it.
**Read suggested play** opens a saved written recommendation when no alternate animation exists.
Unavailable suggestions show the missing evidence beside a disabled action. **Watch original
video** opens synchronized footage for video clips.

**Explore other what-ifs** offers a receiver choice or an existing-carrier run to the
left, upfield or right. These are labeled **Your what-if / Illustration** and stay
separate from the model's suggestion. Other players retain their original paths;
defensive reactions, catches, tackles and outcomes are not predicted. Supported Data
passes missing saved exports are reviewed automatically. See [play choices](play-choices-2026-11-30.md)
for the illustration API. The [November audit](suggestion-availability-2026-11-30.md)
describes the earlier preview. With the current local service and the fitted model,
all 115 bundled Data plays have reviews. Of those, 99 include an illustration
and 16 have text alone. The service uses short-range spatial reviews for 43 runs,
scrambles and sacks. These estimates depend on tracking quality. Video clips may
still lack sufficient evidence for review.

Ball tracking checks the complete clip before publishing positions. Later evidence
can reject an earlier detection or carrier guess, choose another available candidate,
and revise a short gap using both ends. Replacements remain labeled estimates;
unsupported gaps remain unknown. Existing saved uploads receive the same correction
when opened through replay JSON or Big Data Bowl exports. The audit is available in
`provenance.ball.consistency` and the tracking metadata's `ballConsistency` field.

The backend contains Python, FFmpeg, detector/recovery weights and the fitted play model.
The larger Qwen weights are reused when available or downloaded through **Settings & help**.
Uploads, jobs, caches and model downloads live in the application's per-user data directory.
Installed desktop requests are limited to localhost and the application's own browser origin.

Build and package the preview:

```bash
./scripts/build_demo.sh
.venv/bin/python scripts/package_desktop.py "runs/demo/Hindsight Desktop.app"
.venv/bin/python scripts/smoke_desktop_backend.py "runs/demo/Hindsight Desktop.app/Contents/Resources/Backend/HindsightBackend"
```

The Windows player builds with `./scripts/build_windows.sh` after installing the matching
Windows Mono build module. Its native picker is implemented. Build its Python backend on
Windows with `python scripts/package_desktop.py runs/demo/Windows/Hindsight.exe`.
The packaging script compiles the local Windows text reader using 64-bit Windows
PowerShell, .NET Framework 4.8 and WinRT metadata. The reader checks yard numerals
using fonts installed on the machine. Jersey and scoreboard recognition use
Windows OCR and an installed language pack. Windows vision setup uses local
Ollama and Qwen3.5:9b. The Windows analysis workflow produces a service artifact
and tests its API, detector and reader. A full desktop distribution also needs
the Unity player and local weights for YOLO11s, YOLO11x and SAM 2.1 tiny.
Distribution previews lack publisher signing and macOS notarization.

For a normal launch next to a development API on port 8000, use
`Hindsight.exe -hindsightPort 8100` with an available local port from 1024 to
65535. This changes the loopback port for this launch. It does not create a
new application library. To time a new upload in a separate library, use
Python 3.11 or newer from the repository root and specify an unused folder.

```powershell
python -m scripts.benchmark_desktop_upload "C:\Hindsight Desktop\Hindsight.exe" "C:\Film\play.mp4" "C:\Checks\run-01" --verify-shots
```

The benchmark starts the packaged service on its own port. It measures startup
separately, verifies the upload hash and opens each shot in the player. A
film-only result can still pass the transport check. Look for `hasTrack` and
the 3D capture before reporting a completed reconstruction.

## Repository launch

Double-click **Run Hindsight.command** in the repository root. It starts the API on
`127.0.0.1:8000`, opens [the review desk](http://127.0.0.1:8000/demo), and opens the
Mac app if it has been built. Without a Mac build, it opens the Unity project too.
The browser review desk works without a Unity account.

The browser uses the same **Data** and **Video uploads** navigation. Game/Play selectors
identify dataset recordings; Video/Clip selectors group clips by their uploaded file.
New uploads retain filenames; older uploads retain a source identifier. Hollow player
circles mark estimates, filled circles mark observations, and the football is brown.

**Show suggested play** opens labeled original/model views for the same play. Completion
and expected-points estimates are distinct from actual results. Model alternatives do
not establish a catch outcome or predict everyone's reaction to another throw.
The browser is explicitly labeled a **2D replay viewer**. Use the native app for 3D and POV.

**Upload video** sends footage to `POST /video/uploads` with `autoAnalyze=true`.
The page polls `/video/jobs/{id}` and opens the first usable replay when it is ready.
Jobs and results survive API restarts. The native app remembers an accepted ticket
when closed. Its **Analysis progress** button returns to the filename, current stage,
frame counts and elapsed time; active clips also offer **View progress** in the library.
The browser resumes a saved `?job=` URL. Retry/resume and cancellation
controls are available; running cancellation waits for an analysis checkpoint.
An upload may produce several plays. Other processed plays are in **Video uploads**.
If the camera or ball evidence is insufficient, the replay explains why model review is
unavailable. Failed field calibration leaves the original footage available in the
browser without inventing field coordinates. Valid video replays synchronize their
source footage with the replay controls.

Use short, elevated field-view clips first. Leave the Mac awake for background
analysis. The desktop worker queues every qualifying field shot and processes
up to 20 seconds per shot. The fast multi-shot pass requires visible field
markings. Use **Analyze** in **Videos** to try the deeper local search on a
failed clip. A shot can miss part of a play or contain a broadcast replay.
See the [latest benchmarks](instant-review.md) and [meeting guide](meeting-review.md).

## Unity

The project is `packages/replay-engine/hindsight`, using **6000.6.3f1 Apple Silicon**.
The matching editor and Unity Hub are installed on this Mac, with an active license.
Other developers need their own eligible Unity license before compiling or entering
Play mode. Unity owns the account, eligibility and license terms.

After activation, from the repository root:

```bash
./scripts/build_demo.sh
```

The script compiles the Mac native file chooser from `Native/FilePicker.m`, imports
TextMeshPro essential resources, generates and saves `Assets/Scenes/Hindsight.unity`,
runs the actual Unity JSON/timeline checks, and builds `runs/demo/Hindsight Desktop.app`.
It writes `runs/demo/unity-build.log`. Build output and generated native binaries are
ignored by git. Set `UNITY_EDITOR` or `HINDSIGHT_BUILD_PATH` to override their paths.

To compare a locally authored athlete, start the executable with
`-hindsightAthlete "/absolute/path/to/model"`. On Windows use a local drive
path. Put the matching `Varsity.bytes` (HSA2) and `Folds.bytes` (HSF1) exports
in that directory. The [detailed athlete](../packages/replay-engine/hindsight/PlayerDetail)
is a ready-to-use example. The player logs which pair it loads. If either file fails
validation, it uses both packaged files. Omit the flag for normal reviews.

In the editor, **Hindsight → Prepare Demo** generates the scene. Press Play with the
API running. The app bar offers **Data**, **Video uploads**, **Upload video** and
**Settings & help**. The control bar contains replay transport and speed;
the sidebar contains direct camera buttons and the same-play Suggested action. **S** toggles
the selected play's comparison; it never selects the examples library. In video replays,
`~` after a player label marks an estimated position. The observed count excludes those
estimates while keeping the roster visible. Desktop upload picking supports macOS and Windows.
**L** opens the library, **U** opens upload, **H** opens help, and **Esc** closes a panel.
Opening the library or help pauses playback; playback shortcuts do not act behind those screens.

The November 29 Mac build succeeds and runs as a standalone app. Interactive checks
cover recorded replay, camera changes, video examples, receiver alternatives and the
native upload chooser. A fresh packaged-native Oregon upload completed automatically and resumed across an app
restart: 19 retained players across all 62 frames, 16 missing samples recovered and one
corrected. This cold pipeline run took 23 minutes on the M3 Pro; analysis speed remains
a release concern. See the [application report](application-readiness-2026-11-29.md) for
evidence and remaining release work. The unbundled Unity player needs the repository API. Packaging adds the local service;
first-run model setup and publisher signing are separate release checks.

## API and dependencies

Interactive API documentation: [localhost:8000/docs](http://127.0.0.1:8000/docs).
The receiver what-if router now runs in the same API as video analysis and recorded plays.
The project still serves Hindsight `schemaVersion: 1` JSON through `to_play_json`.

To start only the API:

```bash
.venv/bin/python -m uvicorn api.main:app --app-dir apps/api --host 127.0.0.1 --port 8000
```

The existing `.venv` has the project dependencies on this Mac. For a fresh checkout,
create a Python 3.11 environment, install `apps/api/requirements.txt` and
`packages/counterfactual/requirements.txt`, and install the tracking package with
`pip install -e "packages/tracking[video,detect,local-vision]"`. Local model paths and video prerequisites are described in
[video-analysis-api.md](video-analysis-api.md). Recorded plays and example replays do
not require loading the vision models.

The launcher leaves the local API running. Its log is `runs/demo/api.log`; its PID is
`runs/demo/api.pid`. Stop the matching process when finished. The service binds only
to localhost; this is a local demo launcher, not a production deployment.

## Verification

- The [functionality fixes](functionality-fixes-2026-11-29.md) record the latest
  regression, restart, native upload and recovery checks.
- Browser checked: recorded playback, receiver selection, synchronized comparison and
  video replay provenance labels.
- Native picker compiled for Apple Silicon and Intel. The Mac standalone build passes
  actual Unity compilation and the JSON/timeline checks in `DemoVerify.cs`.
- Both Unity targets compile. The Windows GUI has not been exercised on a Windows computer.

The automated data/timeline verification lives in `DemoVerify.cs` and runs during the
Mac build. It checks legacy tracking, all-frame roster presence and observation labels
on three automatic video examples, plus the receiver simulation label and review data.
