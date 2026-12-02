# Hindsight (frontend)

Unity 6.6 (6000.6.3f1, URP 17) app that replays NFL plays from player tracking data, viewed
top-down like a chess game review. Recorded plays interpolate between 10 Hz tracking frames. Suggested plays and receiver
what-if ball paths are labeled model estimates. Runtime code must stay WebGL compatible;
native video file picking currently supports macOS.

Data source: NFL Big Data Bowl 2025 (2022 season, weeks 1-9). Raw CSVs live in `Data/raw/`
(git-ignored, never imported into Unity). `tools/export_plays.py` turns them into play JSON,
which the backend (`footballcapstone/apps/api`) serves. The app loads plays from that API by
default; reading the JSON straight from `Assets/StreamingAssets/plays/` is an offline fallback.

## Layout

```
tools/export_plays.py          CSV -> play JSON exporter (pandas)
Assets/StreamingAssets/plays/  index.json + {gameId}_{playId}.json
Assets/Scripts/
  HindsightApp.cs              composition root, the only scene object
  Data/      PlayData (JSON DTOs), IPlaySource, ApiPlaySource (backend), WebPlaySource
             (StreamingAssets), VideoPlaySource (backend /video: film clips), PlayLoader
  Playback/  PlaybackController, PlayTimeline (sampling), ThrowArc, PlayerView, BallView, TeamColors
  Field/     FieldBuilder (field mesh, lines, hashes, TMP yard numbers, LOS / first down markers)
  Cameras/   CameraRig (top-down, broadcast, first person, third person)
  UI/        PlaybackInput (keyboard), PlaybackHud (TMP overlay), ControlBar (buttons for
             every key, plus a scrubber), ShortcutsModal (? dialog), UiStyle (colors, and
             rounded/icon sprites drawn in code), PlayNavigator + NavCell (quarter > drive >
             play accordion bar), FollowPicker (who the follow cameras ride), Billboard
  Editor/    HindsightSetup (menu: field material, model prefabs, scene object),
             AnimatedPlayerSetup (menu: rigged model + Mixamo clips -> PlayerAnimated.prefab),
             BallModelSetup (menu: Art/Ball/Football.fbx -> BallModel.prefab),
             GoalPostSetup (menu: Art/GoalPost/GoalPost.fbx -> GoalPost.prefab)
Assets/Art/Materials/          Unlit.mat (generated; field colors are instanced from it)
Assets/Art/Ball/               Football.fbx + Textures/ (converted from a Blender file, see CREDITS.md)
Assets/Art/GoalPost/           GoalPost.fbx + Textures/ (converted from a Blender file, rescaled to
                               NFL size: uprights 18'6" apart, crossbar 10 ft, tops 45 ft)
Assets/Art/Players/Models/     rigged humanoid player model (.fbx + textures; first .fbx is used)
Assets/Art/Players/Animations/ Mixamo clips: Idle, Walking, Walking Backwards, Jogging, Fast Run,
                               Jog Backward, Jog Forward Diagonal, Jog Backward Diagonal, and
                               Fall Flat for tackles (.fbx, matched by file name; download
                               "Without Skin")
Assets/Prefabs/                PlayerAnimated.prefab, BallModel.prefab, GoalPost.prefab (generated from the
                               models above; rebuild with the menu items, don't hand-edit)
```

## Setup

1. `python3 tools/export_plays.py` (default: every play of game 2022090800, ~28 MB;
   `--game ID` for another game, `--plays ID ...` for a subset). Needs pandas.
   Clears existing JSON in the output folder first.
2. Start the backend: in `footballcapstone/apps/api`, `uvicorn api.main:app` (see its README).
   Point its `PLAYS_DIR` at the folder you exported to.
3. In Unity: Window > TextMeshPro > Import TMP Essential Resources (once).
4. Hindsight > Setup Scene, then save the scene. This creates `Unlit.mat`, builds the player and
   ball prefabs if they are missing (below), adds a `Hindsight` object with `HindsightApp`, and
   deletes other scene cameras.
5. Press Play.

Player and ball models (each menu item rebuilds its prefab and points `HindsightApp` at it):
- Hindsight > Setup Animated Player: sets the model and clips to Humanoid, builds
  `PlayerLocomotion.controller` (a 2D blend tree on `Strafe` and `Forward`, yd/s relative to
  facing) and `PlayerAnimated.prefab`; the Console lists clip speeds, team-colored meshes and
  triangle count. `PlaybackController` feeds each player's tracking velocity to
  `PlayerView.SetMotion`; paused playback freezes the pose.
- Hindsight > Setup Football Model: builds `BallModel.prefab` (0.5 yd long, about 1.6x real size
  so it reads from far away, long axis +z).
- Hindsight > Setup Goal Post Model: builds `GoalPost.prefab` (origin in the uprights' plane, base
  toward -x). Optional: `FieldBuilder` puts one on each end line (x 0 and 120, base outside the
  field) when `HindsightApp.goalPostPrefab` is set.

`PlayLoader` settings: **Source** (Backend, StreamingAssets or Video), **Api Base Url** (default
`http://localhost:8000`), **Game Id** (0 = first game from `GET /games`). Load errors, including
"is the API running?", show in the HUD status line.

Controls: Space play/pause, Left/Right step a frame, 1-4 speed (0.25/0.5/1/2x), R restart,
N/] next play, P/[ previous play, S toggle the model's suggested version of the play,
G next suggested play (Shift+G previous), F game plays / film clips, C next camera
(Shift+C previous), ? shortcuts.
Keys are not shown on screen: ? (or the bar's ? button) opens a dialog listing them, built
from `PlaybackInput.Shortcuts`, so add new keys there too.

Control bar (above the navigator): the same controls as buttons, so the app is usable with the
mouse alone: icon buttons for previous play / restart / step / play-pause / step / next play,
speed, a scrubber (drag pauses; on a suggested play a gold tick marks where the prediction
starts), Real / Suggested with < > to browse suggested plays, the four camera views, Film, and ?.
Buttons read their state from the playback, loader and camera rig every frame, so keys and
clicks never disagree. Hovering a button shows what it does and its key in the status line.
When the current play has no suggested version, Suggested is disabled; < > still browse.

UI style (`UiStyle`): one translucent rounded bar, borderless buttons with muted text, a faint
fill on hover and a brighter one for the active choice; gold (`UiStyle.Accent`) only for the
model's output. No imported art: rounded rects and icons are drawn from distance functions at
startup and cached.

Suggested plays (backend only): `GET /suggested` lists them, `GET /plays/{id}/suggested` returns
one as play JSON. Frames before `simulationStartFrameId` are recorded, frames from it on are the
model's prediction (the HUD says RECORDED / MODEL PREDICTION); the ball after the throw is a
straight line to the recommended receiver, who is drawn in gold. The model reviews the same Big
Data Bowl 2025 game as the replays (2022090800), but only pass plays it could score: S only works
when the current play has one, G browses all of them. Each suggested play starts 10 frames before
the snap and ends when the ball arrives. Most say `target_was_reasonable` (the gold receiver is
the one who was thrown to); `consider_alternative` plays show a different receiver. To develop
without real data, start the API with `SUGGESTED_PATH=tests/fixtures_suggested.jsonl`.

Film clips (F, or the Film button; `VideoPlaySource`): plays the backend tracked from game footage
(footballcapstone `apps/api/api/video.py`, `docs/video-analysis-api.md`; on the `carrier-ball`
branch until merged). The list is `GET /video/clips` (those with `hasTrack`) plus
`GET /video/examples` (checked examples, which work on a fresh checkout); each loads from
`/video/clips/{name}/tracking` or `/video/examples/{name}/tracking` as ordinary play JSON. S runs
the model, `POST /video/clips/{name}/review`, and shows its `forecast` as the suggested play; the
review's `recommendation.evidence` is mapped onto our `Recommendation` (targeted vs best
alternative receiver). The review only exists for clips the backend has run, and returns 422
with `analysisBlockers` until the automatic pipeline has sufficient field and pass evidence; the header
shows those blockers. Video plays differ from NGS ones:
- Automatic video exports retain a stable known roster across every frame. `observed` and
  `trackingStatus` distinguish sightings from interpolation, coasting and remembered positions.
  `PlayTimeline.PlayerObserved` drives the observed count; estimated players keep their actor
  with a `~` label. Sparse legacy exports still hide actors when no position exists.
- `ball.carrierNflId` says who has the ball; when any frame has it, `PlayTimeline` uses it
  instead of the distance heuristic. `ball.dataOrigin` (detected / carrier / coasted /
  interpolated) is shown in the status line with the on-camera count.
- Jersey numbers appear when automatic OCR has enough evidence; otherwise players use the
  tracker ID (p00..p21). Position roles may be unknown. No home team: `VideoPlaySource` makes the defense the
  home side so one team wears color and the other white.
- IDs are synthetic (game 999000001). Positions are estimates; the header says so.

Cameras cycle top-down > broadcast > first person > third person. The two follow views
ride the ball carrier by default and chase the ball while it is in the air or loose; the
dropdown at the top right (shown only in those views) pins them to one player instead. The
choice carries over to the next play if that player is in it, else it resets to the ball.
First person looks along the body orientation `o` (the data has no gaze) and hides the
ridden player's own mesh.

Incomplete passes (`passResult` "I"): from the arrival event (`PlayTimeline.DeadBallIndex`) the
ball stays where it arrived, drops from carry height with one small bounce, lies level, and nobody
can pick it up. The tracked ball keeps moving 2-12 yd after arrival on BUF @ LA (someone collects
it), which is why it is ignored from there.

Tackles: on a play with a `tackle` or `qb_sack` event, the ball carrier at that frame
(`PlayTimeline.TackledPlayer`) plays the controller's Tackled state (Fall Flat.fbx, optional),
starting `PlaybackController.fallLeadSeconds` (0.5) before the event so they hit the turf about
when the data says they were down. `PlayerView.SetFallen` sets the clip's time from the frame
every update, so scrubbing back stands them up. Their facing is frozen from the start of the fall
(the tracked `o` drifts in the pile), and playback runs past the last frame until the fall ends.
The ball (`PlaybackController.TackleBall`) goes from their hands to the turf about a yard ahead
of them by the tackle event, then rolls `tackleRollYards` (1.2) out to the side, slowing to a stop.

Ball carrier (`PlayTimeline.CarrierAt`): the data has no carrier column, so it is inferred.
Nearest offensive player within 1.5 yd of the ball, kept while within 1 yd; nobody between
`pass_forward` and the pass arrival; defenders only after the throw on an interception; a
new carrier must hold for 3 frames. On the BUF @ LA game this finds the receiver on 49 of
50 completions. Fumbles to the defense and odd ball samples fall back to following the ball.
On completions and interceptions the catch is decided once (`PlayTimeline.FindCatch`): the
eligible player closest to the ball from `pass_arrived` to just after the outcome event caught it,
at the first frame the ball is within 1.5 yd of them, and keeps it until the play ends or a fumble
or lateral. The throw's arc is stretched to that frame, since `pass_arrived` can fire with the ball
still yards short (first play, 2022090800_56: 3.9 yd short, and after the catch the tracked ball
sits 2.5-4 yd off Diggs, which the distance guess alone dropped). Found a catcher on all 55 of
BUF @ LA's completions and interceptions.

Play navigator (bottom bar, fixed width): quarters > drives > plays. Only the quarter and drive
containing the current play are open; opening one takes width from its collapsed siblings.
Clicking a quarter or drive loads its first play; clicking a play loads it. Play cells are
colored by result (green complete, gray incomplete, red INT, blue run, orange sack, teal
scramble, gold TD). Hover shows the play description above the bar.

## Conventions

- Build scene content from code. Avoid hand-editing scene/prefab YAML; use the editor menu.
- Colors are set via `MaterialPropertyBlock` / runtime instances of `Unlit.mat`. Don't use
  `Shader.Find` at runtime: shaders only referenced that way get stripped from WebGL builds.
- Play file/network reads go through `IPlaySource` + `UnityWebRequest`. The upload picker
  returns a user-selected path; `System.IO.Path` only supplies its filename. Editor build
  tooling uses `System.IO` to import resources and create build artifacts.
- Input uses the Input System package (`Keyboard.current`); the legacy Input Manager is disabled.
- After script changes, check `~/Library/Logs/Unity/Editor.log` for compile errors.

## Coordinate system

- 1 Unity unit = 1 yard. Data `(x, y)` maps to Unity `(x, height, y)`.
- Field: x 0..120 (end zones 0..10 and 110..120, goal lines at 10 and 110),
  y 0..53.33 (`160/3`, the exact width used by the data). Hash inner edges at y 23.58 and 29.75.
- **Normalized so the offense always moves toward +x.** For plays with
  `playDirection == "left"` the exporter applies `x = 120 - x`, `y = 160/3 - y`,
  `o = (o + 180) % 360`, `dir = (dir + 180) % 360`.
- Angles (`o` = facing, `dir` = direction of motion): degrees, 0 = +y, clockwise (90 = +x).
  Verified against movement in the data (`dir` matches `atan2(dx, dy)` to within ~0.7 deg).
  This is exactly Unity's yaw about +Y with +y mapped to +z, so `Quaternion.Euler(0, o, 0)`
  is used with no conversion.
- Heights (y): field at 0, players 0..2.05 (6'2"), first-person eyes at 1.89, jersey number at
  2.4, ball on the turf before the snap at 0.15. A carried ball is drawn at the carrier's
  `PlayerView` hold point (tucked under the right arm, 1.15 up) instead of its tracked x/y, which
  wobbles around the carrier; it eases in and out over `carryBlendFrames` (3) at catches, handoffs
  and throws. Otherwise the ball is at its tracked x/y, 1.2 up after the snap.
- Thrown ball: nose along its direction of travel (including the arc) and a spiral of
  `spiralDegreesPerSecond` (2400) of play time, computed from the frame so scrubbing matches.
- Throw arc: data has no ball height. From `pass_forward` (or `pass_shovel`) to the first of
  `pass_arrived`, `pass_outcome_*`, or `pass_tipped`, the ball gets `+4*H*t*(1-t)` where
  `H = clamp(0.15 * throw distance, 1, 12)` yards. Ball x/y always come from the data.

## Play JSON schema (schemaVersion 1)

`index.json` / `GET /plays?gameId=`:

```jsonc
{
  "schemaVersion": 1,
  "gameId": 2022090800,
  "homeTeam": "LA",
  "visitorTeam": "BUF",
  "plays": [                           // one game, ordered by playId (chronological)
    { "id": "2022090800_56",          // used to fetch the play
      "gameId": 2022090800, "playId": 56,
      "quarter": 1,                    // 5 = overtime
      "gameClock": "15:00",
      "driveNumber": 1,                // see "Drives" below
      "possessionTeam": "BUF",
      "down": 1, "yardsToGo": 10,
      "playType": "pass",              // pass | run | sack | scramble | kneel | spike
      "passResult": "C",               // "" for non-pass plays
      "yardsGained": 6,
      "touchdown": false,
      "description": "(15:00) (Shotgun) J.Allen pass short right to S.Diggs ..." }
  ]
}
```

Drives: plays.csv has no drive id. The exporter numbers drives 1..N per game, starting a
new drive when `possessionTeam` changes and at the start of Q3 and OT. Special teams plays
aren't in the data, so this is an approximation. A drive can span two quarters; the
navigator shows it in both. The client requires `plays` to be grouped contiguously by
quarter and drive (true when sorted by playId).

`{gameId}_{playId}.json` / `GET /plays/{id}`:

```jsonc
{
  "schemaVersion": 1,
  "gameId": 2022090800,          // games.csv / plays.csv
  "playId": 56,
  "homeTeam": "LA",              // games.homeTeamAbbr
  "visitorTeam": "BUF",          // games.visitorTeamAbbr
  "description": "...",          // plays.playDescription
  "quarter": 1,
  "gameClock": "15:00",
  "driveNumber": 1,
  "down": 1,
  "yardsToGo": 10,
  "possessionTeam": "BUF",       // offense
  "defensiveTeam": "LA",
  "lineOfScrimmage": 35.0,       // normalized field x (from plays.absoluteYardlineNumber)
  "firstDownLine": 45.0,         // LOS + yardsToGo, capped at the goal line (110)
  "passResult": "C",             // C complete, I incomplete, IN interception, S sack, R scramble
  "frameRate": 10,               // frames per second
  "snapFrameId": 157,            // frameId with frameType SNAP
  "players": [
    { "nflId": 46076, "name": "Josh Allen", "jerseyNumber": 17,
      "club": "BUF", "position": "QB",
      "side": "offense" }        // "offense" | "defense"
  ],
  "frames": [                    // ordered by frameId, one entry per tracking frame
    { "frameId": 1,              // 1-based, contiguous
      "frameType": "BEFORE_SNAP", // BEFORE_SNAP | SNAP | AFTER_SNAP
      "event": null,             // e.g. "ball_snap", "pass_forward", "pass_arrived"; null if none
      "ball": { "x": 35.0, "y": 26.6, "s": 0.0 },   // no o/dir for the ball
      "players": [
        { "nflId": 46076, "x": 30.1, "y": 26.4,     // normalized yards
          "o": 88.2, "dir": 91.0,                   // degrees, 0 = +y, clockwise
          "s": 0.4 }                                // speed, yards/s
      ] }
  ]
}
```

Suggested plays (`GET /plays/{id}/suggested`) are the same shape plus, at the top level:

```jsonc
  "suggested": true,
  "simulationStartFrameId": 6,   // first predicted frameId; earlier frames are recorded
  "realPlayDescription": "...",  // description holds "SUGGESTED (model) — {reason}"
  "recommendation": {
    "decision": "consider_alternative",
    "targetNflId": 3,            // receiver the model recommends
    "targetedNflId": 2,          // receiver the ball actually went to
    "reason": "...", "separationAdvantageYards": 4.2, "caveat": "..." }
```

Notes for producers (exporter or backend):
- Must be deserializable by Unity `JsonUtility`: no top-level arrays, no dictionaries,
  field names exactly as above. Numbers are rounded to 2 decimals.
- Every frame should contain every player in `players`; a player missing from a frame is hidden
  there (video plays rely on this). Players are matched by `nflId`, not array position.
- A frame with no ball hides it. (JsonUtility reads a missing ball as (0, 0), which is how the
  client tells.)
- Bump `schemaVersion` on breaking changes. The client rejects any version other than
  `PlayLoader.SchemaVersion`.

## Raw data notes (verified)

- tracking_week_N.csv columns: gameId, playId, nflId, displayName, frameId, frameType, time,
  jerseyNumber, club, playDirection, x, y, s, a, dis, o, dir, event. Missing values are `NA`.
- Ball rows: `displayName == "football"`, `club == "football"`, `nflId`/`jerseyNumber`/`o`/`dir` NA.
- Every frame has 23 rows (22 players + ball). Plays include long pre-snap periods
  (from `huddle_break_offense`), so playback starts 1.5 s before the snap by default.
- `plays.absoluteYardlineNumber` is in raw (unflipped) tracking x, within ~0.5 yd of the ball at the snap.
- Only `tracking_week_1.csv` is currently in `Data/raw/`.

## Integrated demo additions

`VideoUploadPanel` selects footage, POSTs a multipart upload with automatic analysis, polls
its job, and refreshes the Film index to open a successful result. `ReceiverWhatIfSource`
loads recorded/alternative pairs from the receiver router on the same API. What if toggles
that library; Real/Suggested compares the two plays. `DemoBuild` and `DemoVerify` prepare
and validate the project for the macOS build; see `docs/running-the-demo.md` in the parent
repository. The browser review desk at `/demo` also supports uploads and synchronized
side-by-side playback. Unity compile/runtime verification requires an activated license.
