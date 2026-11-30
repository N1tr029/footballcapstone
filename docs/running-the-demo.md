# Run Hindsight locally

## Launch

Double-click **Run Hindsight.command** in the repository root. It starts the API on
`127.0.0.1:8000`, opens [the review desk](http://127.0.0.1:8000/demo), and opens the
Mac app if it has been built. Without a Mac build, it opens the Unity project too.
The browser review desk works without a Unity account.

The browser has three libraries:

- **Recorded game:** the exported BUF–LA game, with play/pause, scrubbing and speed controls.
- **Video clips:** processed uploads and checked examples. Hollow circles identify estimated
  positions; filled circles identify observations. The football is brown. A constant roster
  does not mean all players were observed or that every identity is correct.
- **Receiver what-if:** seven recorded plays paired with alternative ball paths. Compare
  opens synchronized original/model views and displays completion and expected-points
  estimates. Legacy win-probability estimates are withheld until independently regenerated.
  The alternate ball path uses recorded player trajectories;
  it does not simulate how everyone would react to another throw.

**Upload video** sends footage to `POST /video/uploads` with `autoAnalyze=true`.
The page polls `/video/jobs/{id}` and opens the first usable replay when it is ready.
Jobs and results survive API restarts. The native app remembers an accepted ticket
when closed; the browser resumes a saved `?job=` URL. Retry/resume and cancellation
controls are available; running cancellation waits for an analysis checkpoint.
An upload may produce several plays. Other processed plays are in the Video clips list.
If the camera or ball evidence is insufficient, the replay explains why model review is
unavailable. Failed field calibration leaves the original footage available in the
browser without inventing field coordinates. Valid video replays synchronize their
source footage with the replay controls.

Use short, elevated field-view clips first. Analysis uses the local Qwen model and GPU;
leave the Mac awake and plugged in. The worker currently selects at most ten field
shots from an upload; it does not process every play in a full game.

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
runs the actual Unity JSON/timeline checks, and builds `runs/demo/Hindsight.app`.
It writes `runs/demo/unity-build.log`. Build output and generated native binaries are
ignored by git. Set `UNITY_EDITOR` or `HINDSIGHT_BUILD_PATH` to override their paths.

In the editor, **Hindsight → Prepare Demo** generates the scene. Press Play with the
API running. The control bar offers **Film**, **What if**, and **Upload**, alongside
playback controls, the Real/Suggested toggle, and four camera views. In video replays,
`~` after a player label marks an estimated position. The observed count excludes those
estimates while keeping the roster visible. Desktop upload picking supports macOS;
other platforms can use the browser review desk.

The November 29 Mac build succeeds and runs as a standalone app. Interactive checks
cover recorded replay, camera changes, video examples, receiver alternatives and the
native upload chooser. Automatic analysis of a fresh native upload is a separate
acceptance check; see the [project audit](project-audit-2026-11-29.md) for its result
and remaining release work. The app still depends on the separately running API and
local model installation. This is not yet a portable installer for a clean computer.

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
- Windows packaging and Windows native upload picking have not been verified.

The automated data/timeline verification lives in `DemoVerify.cs` and runs during the
Mac build. It checks legacy tracking, all-frame roster presence and observation labels
on three automatic video examples, plus the receiver simulation label and review data.
