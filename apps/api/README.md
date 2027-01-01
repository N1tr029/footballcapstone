# apps/api

Hindsight serves a local analysis workspace, processes short video clips
and projects player positions from recorded passes. It also serves two
sets of existing files to Unity.

- **Plays**: Hindsight's play JSON (schemaVersion 1, see
  `packages/replay-engine/hindsight` README), from
  `Assets/StreamingAssets/plays/`.
- **Model reviews**: `packages/counterfactual/reports/decisions.jsonl`, converted
  to the roles.md `Recommendation` shape by
  `gridiron_counterfactual.recommendation.from_report`.

## Run the workspace

On Windows, run `.\scripts\start-hindsight.ps1` from the repository root
and open [the workspace](http://127.0.0.1:8765/). The launcher uses uv and
stores dependencies and the detector under `%LOCALAPPDATA%\Hindsight`.

For a manual setup, use Python 3.11 and download
[OpenCV's YOLOX-S model](https://huggingface.co/opencv/object_detection_yolox/blob/main/object_detection_yolox_2022nov.onnx).
Use the local path to the ONNX file in the environment variable below.

```bash
cd apps/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-workspace.txt
export HINDSIGHT_YOLOX_MODEL=/path/to/object_detection_yolox_2022nov.onnx
uvicorn api.main:app --host 127.0.0.1 --port 8765
```

Open [API docs](http://127.0.0.1:8765/docs) to try the endpoints.
The smaller `requirements.txt` supports serving plays and reviews.
Keep this development server on loopback. It has no authentication.

### Analyze a clip

Run this example from the repo root in a POSIX shell.

```bash
studio=packages/replay-engine/hindsight/Studio
curl -f -F "video=@$studio/Scrimmage.mp4" http://127.0.0.1:8765/analysis/video
curl -f -F "video=@$studio/Drill.mp4" -F "calibration=<$studio/Calibration.json" \
  http://127.0.0.1:8765/analysis/video
```

Send a single continuous MP4 or MOV up to 50 MiB and 1920×1080. Only
`video` is required. The analyzer keeps at most 150 frames or 140 million
pixels for tracking. Automatic imports that would exceed this budget
sample up to the first 15 seconds at 10 Hz and up to 720p for typical
30 or 60 fps sources. Manually pinned clips use the original resolution
and frame rate within the same budget. Check `quality.truncated`,
`quality.analysis_frames` and `provenance.resampled`. Timestamps and
`source_frame` refer to the original clip in both cases. The API accepts
one analysis at a time per worker and deletes temporary files after each request.

In automatic mode, the [local field estimator](../../packages/tracking/AUTO_FIELD.md)
looks for stripes, hash marks and boundaries. The detector tests overlapping
crops when people look small. Set `wide` to true or false in the optional
settings to override that choice.

- With `mode="field"`, check `provenance.relative`. A relative fit places a
  central visible stripe at X=60 by convention. X increases to screen right.
  The true yard number and direction of attack are unknown.
- With `mode="image"`, tracks stay in normalized image coordinates. The
  analyzer omits field distances, speeds, team labels and forecasts.
- Each `coverage.frames` row includes `verified_ids` that match distinct
  detections. `unverified_ids` can contain short interpolated gaps. The
  workspace hides those markers and leaves a break on the path. The
  estimated jersey groups can include officials or sideline personnel.
  `peak_verified` counts simultaneous matches and `quality.tracks` counts
  distinct track IDs accumulated over the whole shot.

The optional `calibration` form field contains JSON. For a manual fit supply 4–12 first-frame
`points` spread across the shot. Each point pairs normalized image
`u,v` from the top left with field `x,y` in yards. X runs from 0 to 120
in the direction of attack. Y runs from 0 to 53⅓ toward the offense's right.
Choose `level` from `nfl`, `college` or `high_school`. Set `propagate` to
false for a fixed camera. The zero-based `snap_frame` defaults to 0.

Samples use seconds relative to the snap and speeds in yards per second.
The output includes `u,v` for visible projected positions when the camera
pose is known. Track IDs are local to a clip. The agreement score measures
overlap with distinct detections. Check warnings and the overlay for drift
or identity swaps. Contact estimates rely on jersey color and proximity.
The detector does not assign possession.

Each entry in `movement` describes a track. Distance covers only the
reported usable time. Peak speed is the highest sustained displacement
over half a second. A turn requires at least 45 degrees and 1.75 yards
of displacement in each adjacent half-second. The closest opposing
jersey measurement uses a three-sample median to reduce one-frame jumps.
Missing values indicate insufficient evidence.

For well-observed runners at the end of the clip, `projection` adds
an estimated field position 0.5 seconds beyond the last sample. Its
`t` and `source_frame` locate the starting observation. The motion model
uses nine smoothed positions and requires no team or role assignments.
Its reference error radius comes from noisy held-out plays in one game.
It cannot account for all sources of camera or tracking error.

### Forecast a pass

Try [the example pass](http://127.0.0.1:8765/plays/2022090800_1030/forecast?horizonFrames=10).
Both forecast endpoints accept `horizonFrames` from 1 to 30 in tenths
of a second (default 10) and an optional `targetNflId`. The JSON input
requires a Hindsight v1 play with 22 known roster members, 10 Hz tracking
normalized to +X, a snap and a pass release. Processing stops at the
release. Anonymous video output alone lacks these inputs. Check
`trainingGame` before interpreting results. The model projects separation
in yards. It does not estimate win or completion probability.

## Point Hindsight at it

No Unity code changes. On the scene's `PlayLoader`, set **Source** to `Remote`
and **Remote Base Url** to `http://127.0.0.1:8765/plays`. `WebPlaySource` then
requests `/plays/index.json` and `/plays/{id}.json`, which this API serves.

In a WebGL build the page runs on another origin; CORS is open, so that works.

## Endpoints

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/health` | Counts of games, plays, reviews, simulated and suggested plays loaded |
| POST | `/analysis/video` | Estimated tracks, movement, half-second projections, camera coverage, proximity events and warnings |
| GET | `/plays/{id}/forecast` | Projected positions and separation for a bundled pass |
| POST | `/forecast` | The same projection for a submitted Hindsight v1 play |
| GET | `/games` | Games with an index loaded |
| GET | `/plays` (also `/plays/index.json`) | Play index for one game; pass `?gameId=` when several are loaded |
| GET | `/plays/{id}` (also `/plays/{id}.json`) | One play with all frames, exactly as exported |
| GET | `/plays/{id}/suggested` | The model's suggested play, with start frame, events, ball and reason (see below), or 404 |
| GET | `/suggested` | Every play with a suggested play, with the model's decision, recommended receiver and reason |
| GET | `/plays/{id}/optimal` | The model's simulated version of the play (same play JSON, `"simulated": true`), or 404 with how to generate it |
| GET | `/plays/{id}/compare` | `{ playId, hasCurrent, hasSuggested, hasOptimal, current, suggested, optimal, recommendation }`: everything about one play in one call |
| GET | `/optimal` | Every play that has a simulated version, as `{ playId, optimalPlayId }` |
| GET | `/plays/{id}/recommendation` | The play model's review of that play, or 404 |
| GET | `/recommendations` | IDs of every reviewed play |
| POST | `/admin/reload` | Re-scan files after re-exporting or re-running the model |

Play IDs are `{gameId}_{playId}`, e.g. `2022090800_56`.

## Configuration

| Variable | Default |
| --- | --- |
| `PLAYS_DIR` | The first of `data/unity-plays/`, `packages/replay-engine/hindsight/Assets/StreamingAssets/plays`, `tests/fixtures/hindsight-plays` that holds an `index.json` |
| `DECISIONS_PATH` | `packages/counterfactual/reports/decisions.jsonl` |
| `SUGGESTED_PATH` | `packages/counterfactual/reports/suggested_plays.jsonl` |

The `PLAYS_DIR` fallback means the API keeps working when the Unity app moves to
its own repository: `whatif` then writes to `data/unity-plays/`, and the real
plays are pinned under `tests/fixtures/hindsight-plays/`.

`PLAYS_DIR` is scanned recursively. The exporter clears its output folder on
every run, so to serve several games, export each into its own subfolder.

## Suggested plays

`decision_engine.py` writes `reports/suggested_plays.jsonl`: per play, the recorded
frames up to the throw, then the model's forecast frames, a ball, events, and the
reason for its recommendation. `api/suggested.py` converts each line to Hindsight
play JSON, flipping plays that go left the same way Hindsight's exporter does.
Besides the usual fields, a suggested play has:

| Field | Meaning |
| --- | --- |
| `simulationStartFrameId` | First frame that is the model's prediction. Earlier frames are recorded tracking. |
| `sourceFrameId` | The last recorded frame the prediction starts from. |
| `frames[].event` / `frames[].events` | `ball_snap`, `pass_forward` (inferred), `pass_arrived` (simulated). |
| `frames[].ball` | On every frame. `dataOrigin` says how: the passer's position before the throw, then a straight line to the recommended receiver. |
| `recommendation.targetNflId` | The receiver the model recommends. `targetedNflId` is who actually got the ball. |
| `recommendation.reason` | The model's explanation in plain English. |
| `players[].oSource` on frames | `measured` on recorded frames, `assumed` on predicted ones (body angle is carried from the last recorded frame). |

Unity ignores fields beyond schemaVersion 1 until `PlayData` declares them.

The current suggested plays come from the 2025 release and carry real clubs,
jersey numbers, quarter, clock, down and distance, for game 2022090800, the same
game as the replays, so `/compare` has the real play and the suggested one side by
side. The converter still reads the older 2026 payloads, which have none of that:
clubs `OFF` and `DEF`, jersey numbers 0, down and distance from `decisions.jsonl`.

To produce the file, run `decision_engine.py` (Landon's README has the command)
and copy `reports/suggested_plays.jsonl` to `SUGGESTED_PATH`, then `POST /admin/reload`.

## Current play vs. the model's version

`/plays/{id}` is the play as recorded. `/plays/{id}/optimal` is the play model's
forecast of the same play: it starts at the throw and shows where the model
predicted everyone would be when the ball arrived. It is not a different play
call drawn from scratch. It is the model's expectation of this one, and its
verdict on whether another receiver was more open comes from the same run.

Simulated plays are generated offline, not per request:

```
python -m gridiron_counterfactual whatif 2022090800_56   # one play
python -m gridiron_counterfactual whatif --worst 5       # the five the model most disputes
```

then `POST /admin/reload` (or restart) to pick them up.

## Known gaps

The play model reviews one game at a time (game 2022090800 by default), so
`/suggested` and `/recommendations` cover that game. Rerun `decision_engine.py
--game-id` for another one.

## Tests

From the repo root: `pytest apps/api/tests`. The suite builds its own fixture
files, plus one test that loads the real exported plays when they are present.
