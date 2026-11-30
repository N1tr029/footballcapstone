# apps/api

HTTP service for replay and video analysis. It serves exported plays and model
reviews, and runs uploaded footage through the tracking pipeline:

- **Plays**: Hindsight's play JSON (schemaVersion 1, see
  `packages/replay-engine/hindsight` README), from
  `Assets/StreamingAssets/plays/`.
- **Model reviews**: `packages/counterfactual/reports/decisions.jsonl`, converted
  to the roles.md `Recommendation` shape by
  `gridiron_counterfactual.recommendation.from_report`.
- **Video analysis**: `/video/uploads` starts automatic analysis by default:
  field calibration, detector-seeded SAM 2 identities, backward crossing checks,
  ball/pass inference and optional jersey OCR. Poll `analysisJobId`, then consume
  Hindsight replay JSON or model inference. Optional assisted routes, Big Data
  Bowl CSV/rows and browser replay/ball previews remain available.
  Job payloads, progress and results persist in `data/runs/video-jobs.sqlite3`;
  interrupted jobs resume after API restart. `GET /video/jobs` lists tickets and
  `POST /video/jobs/{id}/retry` or `/cancel` controls them.
  The [frontend integration guide](../../docs/video-analysis-api.md) includes the
  request sequence, JSON shape, setup and a checked example for developing the UI.

## Run

```
cd apps/api
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn api.main:app --reload
```

Open http://localhost:8000/docs to try every endpoint.

For video analysis, use the root-based setup in the
[frontend guide](../../docs/video-analysis-api.md). `GET /video` discovers the
video routes. `GET /video/examples/nfl_sf_sea/tracking.csv` and
`GET /video/examples/nfl_sf_sea/tracking` return CSV and Hindsight play JSON on a fresh
checkout, without downloading models. Video code currently lives on `carrier-ball`;
it must be merged before a checkout of `main` will expose these routes.
`GET /video/examples/nfl_sf_sea_auto/tracking` serves the separate automatic example.
Video replay JSON retains every known roster actor on every frame. Missing
positions are interpolated between sightings, or briefly coasted to a remembered
position. Teams stay fixed and `observed`/`trackingStatus` distinguish filled
positions. Original observation data remains available for model analysis.

## Point Hindsight at it

On the scene's `PlayLoader`, set **Source** to `Backend` and **API Base Url**
to `http://localhost:8000`. The app requests this API's game index and play routes.
Use **Film** for analyzed clips and **What if** for receiver alternatives.

In a WebGL build the page runs on another origin; CORS is open, so that works.

## Endpoints

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/health` | Counts of games, plays, reviews, simulated and suggested plays loaded |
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
