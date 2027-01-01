# Hindsight · Football Capstone

This branch contains the Windows web workspace and the original player studio.
For the current desktop app, including tackle review and RTX support, see
[`codex/varsity-desktop`](https://github.com/N1tr029/footballcapstone/tree/codex/varsity-desktop).

Hindsight turns a short football clip into field tracks and uses recorded
passes to compare how much space receivers could have after the throw.

[Watch the 24-second demo](packages/replay-engine/hindsight/Studio/Hindsight.mp4) · [Inspect the player models](packages/replay-engine/hindsight/Studio/README.md) · [Read the realism notes](packages/replay-engine/hindsight/Studio/Realism.md)

## Try Hindsight

On Windows, install [uv](https://docs.astral.sh/uv/) and run this from the repository root in PowerShell.

```powershell
.\scripts\start-hindsight.ps1
```

Open [Hindsight](http://127.0.0.1:8765/). The launcher prepares Python 3.11
and the dependencies in `%LOCALAPPDATA%\Hindsight`. On first run it fetches
the [OpenCV YOLOX-S detector](https://huggingface.co/opencv/object_detection_yolox)
and verifies the download. Clips are processed on this PC. Press Ctrl+C
in the server window to stop it. See [the API guide](apps/api/README.md)
for other platforms.

1. **Film analysis.** Choose **Open clip** for a continuous MP4 or MOV.
   Hindsight starts tracking on upload. Try **11 vs 11** to run the same
   automatic detector on a wide synthetic shot, or **Analyze clip** for
   a six-player drill with known landmarks. Scrub the video, tap a marker
   and jump to the fastest half-second or closest observed opponent.
   A dashed extension shows a half-second projection for runners with
   reliable tracking through the end of the clip. Use **Save diagram** to
   keep a [PNG of the field](packages/replay-engine/hindsight/Studio/Movement.png)
   or **Save JSON** for the measurements. Track IDs only apply to that clip.
   If the field scale is uncertain, the app keeps the tracks on the video
   and withholds yardage. Use **Mark field manually** to supply at least
   four known field positions on the first frame.
2. **[Pass forecast](http://127.0.0.1:8765/#forecast).** Select a recorded
   pass, a time after release and a receiver. The model uses tracking
   through release to estimate distance to the closest defender. The
   bundled game was used in training. This example cannot establish
   accuracy on a new game or estimate completion odds.
3. **[Player studio](http://127.0.0.1:8765/studio/Player.html).**
   Orbit the player in 3D, compare the low sun to the afternoon light
   and scrub through the cut from the cleat camera. The browser loads
   the original Unity mesh and motion solver output. Select **Compare
   renders** for Blender views of the same athlete.

**In view** counts tracks matched to separate detections at the current
sample. Crowds, missed detections and cropped camera angles can hide
players. Officials can appear, and one person may have multiple track IDs.
The automatic [field fit](packages/tracking/AUTO_FIELD.md) can measure
relative yards without identifying the exact yard line or direction of
attack. The separate pass forecast needs positions for all
22 players, their roles and recorded snap and release events. Neither
team colors nor track IDs alone provide that information.

## Implementation

| Component | What it provides |
|---|---|
| [Workspace and API](apps/api) | Browser controls, local clip analysis, forecasts, play files and model reviews |
| [Tracking](packages/tracking) | Detection, field calibration, camera registration and paths in yards |
| [Counterfactual model](packages/counterfactual) | Projected positions at a chosen horizon and comparisons for eligible receivers |
| [Anonymous movement model](packages/counterfactual/MOTION.md) | Half-second projections for sufficiently visible tracks without player labels |
| [Hindsight in Unity](packages/replay-engine/hindsight) | Tracked movement, original skinned players, equipment, field and cameras |

Tests run against exported plays and the fitted model. They cover coordinate
conversions, release timing, the input to the predictor and the API.
Win probability remains a research goal. The corresponding model fields
are currently null.

---

## Longer-term pipeline

1. **Ingest** — play-by-play and (where available) player tracking for a game.
2. **Game engine** — derive drives, series, personnel, field position and a
   situational record for every snap.
3. **Detection** — find the plays that mattered. Not a fixed list of "highlights":
   leverage, win-probability swing, and situational leverage work it out.
4. **Clips** — cut the video for the moments worth looking at.
5. **Analysis** — explain each moment against this team's own tendencies, not a
   league average.
6. **What If** — simulate the alternative call and show it beside the real one.

---

## Layout

```
apps/
  desktop/          The app shell and UI
  api/              Service layer + the game pipeline
packages/
  shared/           Schemas shared between Python and TypeScript (empty; stream 4)
  tracking/         Data providers, player tracking, play-by-play store
  game-engine/      Field geometry, drive/series semantics, team tendencies
  play-detector/    Rules-based detection of decisive plays
  counterfactual/   Play-outcome model, defensive response models
  replay-engine/    Field replay renderer — hindsight/ (Unity) + prototype/ (three.js)
  ui/               Design system
services/
  video-worker/     Clip cutting and export
  simulation-worker/Counterfactual and render jobs off the request path
infrastructure/     Database, queue, object storage
docs/               Architecture and design notes
tests/
```

---

## Principles carried over from APEX

- **Tracking data never touches a database row.** Columnar files on disk; the
  database holds the semantic result with a pointer.
- **One timeline.** Video frames and tracking frames share a single clock. Get this
  wrong and every explanation attached to a clip is wrong too.
- **Detection is rules-based, on purpose** — with a `Detector` protocol so a learned
  model can drop in beside the rules later.
- **The model recommends; the simulator decides.** The LLM sees structured game
  state, never raw tracking, and proposes a call. Whether it *works* is decided
  afterwards by the outcome model.
- **You are compared against yourself.** References are this team's own tendencies
  and this team's own results in that situation.
- **The simulation is never presented as fact.** Every simulated frame is labelled,
  outcomes are a distribution, and every assumption is logged and shown.

---

## Tests

```bash
python -m pip install -r apps/api/requirements-workspace.txt
python -m pytest
```

Run from the repo root. The package directories are on the test path via
`pytest.ini`. Some tests need local footage, detector weights or a generated
[drill reference](packages/replay-engine/hindsight/Studio/README.md#pursuit-drill-and-demo).
Use `python -m pytest -rs` to see which optional inputs are missing.
With Chrome, Node.js and Playwright installed, start the workspace.
Run `node scripts/check-workspace.cjs` to exercise the film, export,
pass and 3D workflows at desktop and phone widths. This check needs WebGL 2.
Set `HINDSIGHT_SCREENSHOTS` to an output directory for screenshots.

### Watch a game, and what the model would have done instead

```bash
python -m gridiron_counterfactual whatif --worst 5
```

Reviews the passes in the game the Unity app ships, ranks them by how much more
separated the model thinks the best alternative receiver was, and writes each
forecast as a second play immediately after the one it argues with. Then open the
Unity project, **Hindsight > Setup Scene**, press Play: load a real play, watch it,
press `N` for the alternative. `C` cycles top-down / broadcast / player view, `V`
rides the next player.

`--no-write` prints the reviews without touching the app. Named plays work too:
`whatif 2022090800_2908`.

### Watch a clip you tracked from video

```bash
python -m gridiron_tracking render nw_michigan      # video -> tracking (already done)
python -m gridiron_tracking unity nw_michigan       # tracking -> the Unity app
```

The clip appears in the navigator beside the measured plays, which is the comparison
worth having in front of anyone judging this. **Read `data/runs/<clip>/report.txt`
first** — 80% of tracks hold a player of their own on that clip, and a smooth replay
of a bad track is exactly as convincing as a smooth replay of a good one.

## Prototype

[`packages/replay-engine/prototype`](packages/replay-engine/prototype) — the Philly
Special, Super Bowl LII, rebuilt as a scrubbable 3D replay from timed keyframes in
the shared field coordinates. One play, no build step, hand-authored positions. It
exists to prove the data model animates.

---

## Team

Capstone project.

| | GitHub | Stream |
|---|---|---|
| Hassan | [@N1tr029](https://github.com/N1tr029) | 2 — footage → tracking |
| Landon | [@landonDuba](https://github.com/landonDuba) | 3 — play model |
| Jeremy | [@EllisJeremy](https://github.com/EllisJeremy) | 5 — app & frontend |
| Abhi | [@chadiveabhi](https://github.com/chadiveabhi) | |
| Connor | [@connorh27](https://github.com/connorh27) | |

Merged in from where the work was done, every contributor's history intact:

| from | to |
|---|---|
| [`landonDuba/capstone-ML-model`](https://github.com/landonDuba/capstone-ML-model) | `packages/counterfactual` |
| [`EllisJeremy/hindsight-frontend`](https://github.com/EllisJeremy/hindsight-frontend) | `packages/replay-engine/hindsight` |

Both by `git subtree`, so `git log` still shows who wrote what.

---

## Further reading

- [docs/roles.md](docs/roles.md) — how the work splits across the five of us
- [docs/animation.md](docs/animation.md) — why the player views are wrong, and the plan
- [docs/architecture.md](docs/architecture.md)
