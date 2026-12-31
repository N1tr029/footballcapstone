# Hindsight tracking evidence

These measurements describe the previously saved tracks. See [instant film review and new upload measurements](instant-review.md) for the current default.

**December 13, 2026 · macOS desktop preview 0.2.0**

Use the reconstruction to find a moment, then check the source film before grading a player. In the saved SF/SEA upload, the replay shows 22 players throughout the play. At the inferred throw, **13 players had tracking samples**. At arrival, **seven did**. A defender drawn in the open field could be at an estimated position.

There is enough evidence to check two players on this pass, count how often the tracker had support for a position, and measure the elapsed time of a previous upload. The available footage lacks independently verified coordinates and identities for all players across games. **A general accuracy percentage, a sub-yard guarantee and real-time processing claims remain unsupported.**

## What the desktop actually serves

I read the local service on port 8000. `/desktop/status` returned `0.2.0-preview` and provider `mlx`. The library held two saved upload tracks and four bundled examples. These cover **three distinct plays**. I exported all six raw tracks again with the [current Python exporter](../packages/tracking/gridiron_tracking/video_play.py) in the working tree based on `7281007`. Every `frames` array and `trackingQuality` object matched its desktop response exactly. This checks export behavior. The detector and identity models were not rerun.

One player sample is one retained player at one 10 Hz replay instant. The denominator includes the entire retained roster, even when a player leaves the picture. The table counts the API's `observed` flag. [Automatic resampling](../packages/tracking/gridiron_tracking/auto_identity.py) can bridge source observations up to 0.25 seconds apart. An observed sample therefore has tracking support but may lack a detection at that exact instant. The [replay layer](../packages/tracking/gridiron_tracking/replay_stability.py) fills remaining gaps for display.

| Saved result | IDs × frames | Observed samples | Display estimates | Ball positions for analysis / replay | Source frames with ball sightings |
|---|---:|---:|---:|---:|---:|
| SF/SEA upload, automatic | 22 × 97 | 1,344 / 2,134 (63.0%) | 790 | 74 / 97 | 7 |
| Oregon / WSU upload, automatic | 19 × 62 | 837 / 1,178 (71.1%) | 341 | 7 / 7 | 0 |
| [SF/SEA example, automatic](examples/nfl_sf_sea_auto.track.json) | 22 × 97 | 1,381 / 2,134 (64.7%) | 753 | 70 / 97 | 7 |
| [SF/SEA example, assisted](examples/nfl_sf_sea.track.json) | 22 × 97 | 1,646 / 2,134 (77.1%) | 488 | 95 / 97 | 7 |
| [Northwestern / Michigan example, automatic](examples/nw_michigan_auto.track.json) | 22 × 50 | 782 / 1,100 (71.1%) | 318 | 12 / 12 | 0 |
| [Oregon / WSU example, automatic](examples/oregon_wsu_auto.track.json) | 19 × 62 | 837 / 1,178 (71.1%) | 341 | 7 / 7 | 0 |

The ball column gives two counts on the replay clock. For the SF/SEA upload the replay derives 93 positions from carriers and four from interpolation. Only seven original video frames supplied accepted airborne sightings. Oregon has six carrier estimates and one interpolation across 62 replay frames. The Oregon and Northwestern clips do not qualify for automated pass review. Neither installed upload yielded a confirmed jersey number.

The SF/SEA upload reports **98.5% detector agreement**. [The verifier](../packages/tracking/gridiron_tracking/verify.py) projects tracked positions back into the image and counts matches to distinct person boxes. A track can match a teammate's box after an identity swap. An incorrect calibration can also agree with its own projection. This metric cannot establish identity, yard accuracy or the fraction of visible athletes recovered. Likewise, `analysisReady` indicates eligibility for downstream analysis.

Earlier [upload validation](video-upload-validation.md) used a 65-frame Northwestern result and different Oregon tracking and ball outputs. Those historical counts belong to their own runs. The table above uses today's API responses, including [ball consistency corrections](ball-consistency-2026-11-30.md).

## One pass against operator review

The [SF/SEA review](calibration/nfl_sf_sea-review.json) records five passer and nine receiver field positions plus snap, throw and catch frames. The assisted example uses these inputs, so it is excluded from this check. Both automatic tracks have empty operator-anchor lists. These points come from manual interpretation of one development clip with [assisted field calibration](calibration/nfl_sf_sea.json). They are approximate references and share potential calibration error.

I associated tracks by the automatic pass roles before measuring distances. For each manual frame I selected the closest 10 Hz instant, within 37 ms in all cases. I used the raw field coordinates when available, counted missing positions separately, and also checked the coordinates shown in the replay after reversing field mirroring.

| Automatic result | Raw samples available | Median raw distance | Largest raw distance | Raw samples within 1 yd | Median display distance, all 14 |
|---|---:|---:|---:|---:|---:|
| Installed SF/SEA upload | 13 / 14 | 0.401 yd | 1.993 yd | 12 / 13 | 0.411 yd |
| Bundled SF/SEA example | 13 / 14 | 0.428 yd | 2.782 yd | 11 / 13 | 0.454 yd |

The upload lacks a receiver observation at original frame 1750. The bundled example lacks a passer observation at frame 1695. Both display positions are interpolated. Repeated samples of the same two athletes cannot establish performance for linemen, defenders or a different game.

| Event | Operator frame | Automatic frame in original video | Difference at 29.97 fps |
|---|---:|---:|---:|
| Snap | 1672 | 1672 | 0 |
| Throw | 1769 | 1764 | 0.167 s early |
| Arrival compared with reviewed catch | 1780 | 1779 | 0.033 s early |

Both automatic versions gave these timings. The operator noted approximately ±2 frames of uncertainty for the throw and catch. The throw falls outside that range. An inferred arrival alone cannot verify a completed pass.

For alignment, the trimmed upload starts at original frame 1575. I compared upload frames 97, 120, 189, 204 and 230 against the original at offsets 1575 ± 6. The lowest mean absolute grayscale difference at 192 × 108 pixels selected +1575 at all five instants. The same check on six Oregon frames selected +135.

## What the other labels can tell us

The local, uncommitted `data/labels/labels.json` contains 244 ball labels across seven clips. The [duplicate-click filter](../packages/tracking/gridiron_tracking/labelling.py) discarded 25 consecutive exact repeats, leaving 87 marked visible and 132 marked hidden. In the overlapping windows, Oregon had 21 visible labels on original frames 135–506 and Northwestern had 12 on frames 150–299. Both automatic tracks reported zero accepted ball sightings. The labels include balls in players' hands, and the clips overlap development data. This discrepancy warrants film review. It cannot measure held-out flight detection recall.

The earlier [automatic upload trials](video-upload-validation.md) also report two low-angle clips that failed field calibration and one obstructed view rejected before tracking. The successful saved outputs alone would conceal those failure modes.

## Processing time

The installed service retained five analysis jobs. Two produced tracks. One completed without a track, one failed and one was cancelled. Some reused the same source, so a success rate calculated from these tickets would be misleading.

| Historical job | Observed duration | Interpretation |
|---|---:|---|
| Oregon `4ed342eff508` | 1,380.86 s (23 min 1 s) | First attempt. Detection, registration, tracking and rendering were marked computed. The selected 372-frame window at 59.94 fps lasted 6.206 s. Elapsed time was **222.5×** the clip duration, or **0.269 source frames per wall second**. |
| SF/SEA `5853a0b18644` | 5,824.84 s | Cached detection and registration. [Sleep and restart](ui-audit-2026-11-30.md#fresh-native-upload-acceptance) interrupted the job. It resumed on attempt two. Excluded from speed estimates. |

Elapsed time is `finished - started` in `/video/jobs`. A single fully computed job does not establish average performance, startup cost or throughput of the current build. The replay's 10 Hz clock describes output sampling. The [earlier SAM timing experiment](functionality-fixes-2026-11-29.md#performance-experiments) covered only 12 frames of one processing stage.

### Fresh detector timings

I reran the person detector on the saved video windows on an Apple M3 Pro with 18 GB of memory. The probe used the project environment, YOLO11x at 1280 pixels, confidence 0.25, PyTorch 2.14.0 and MPS. It opened each local upload, decoded all frames, ran detection on the source frame indices in the saved `identity.sourceBoxes`, and waited for MPS to finish each call. Importing and constructing the detector took 1.861 seconds before either measurement.

| In run order | Source frames | Detector calls | Decode and detection | First call |
|---|---:|---:|---:|---:|
| SF/SEA, 9.68 seconds | 290 | 98 | 26.392 s | 3.106 s |
| Oregon / WSU, 6.21 seconds | 372 | 63 | 14.866 s | 0.225 s |

The first clip includes warm-up. The second reused the loaded detector. This probe excludes field registration, track assignment, mask propagation, recovery, ball inference, output rendering and queuing. The two rows isolate one part of the pipeline. Using them to predict when a coach can open a new full reconstruction would give an unrealistically short wait.

For a service estimate, save per-stage timestamps, cache hits, input duration, frame rate, hardware and completion status. Measure upload to playable film and upload to usable tracking separately. Count jobs that produce no track. Report median and 90th percentile across new clips, with interrupted jobs and warm-cache reruns in separate groups.

## Controlled benchmark

I reran the [synthetic camera benchmark](../packages/tracking/gridiron_tracking/bench/__main__.py) on the first eight plays with snaps in Big Data Bowl game 2017090700. It projects recorded player coordinates into simulated boxes at 30 fps, supplies the snap and field landmarks, and estimates tracks from those boxes. This bypasses video detection, automatic field recognition and the upload path's SAM identity tracker.

| Conditions, each row adds the indicated change | Mean of play medians | Mean of play 95th percentiles | Mean matched coverage | Assignment switches | Plays passing all thresholds |
|---|---:|---:|---:|---:|---:|
| Supplied IDs, clean boxes and calibration | 0.080 yd | 0.265 yd | 97.4% | 12 | 7 / 8 |
| Add noisy, missing and false boxes | 0.140 yd | 0.365 yd | 97.2% | 21 | 7 / 8 |
| Add 2 px calibration noise | 0.395 yd | 0.655 yd | 97.2% | 39 | 6 / 8 |
| Associate by distance without IDs | 0.396 yd | 0.677 yd | 96.8% | 115 | 3 / 8 |
| Replace body boxes with helmet boxes | 0.649 yd | 1.098 yd | 96.8% | 176 | 2 / 8 |

The [scorer](../packages/tracking/gridiron_tracking/bench/score.py) pairs players separately at each instant, allowing matches within three yards. Errors include matched samples only. A switch occurs when the predicted ID matched to a reference player changes. The unlabeled body-box run had 444 misses and nine false positives. A play passes with median error ≤1 yd, 95th percentile ≤2 yd and ≤5 switches. The similar median errors in rows three and four illustrate how a location score can conceal broken identity continuity.

## Reproducing the checks

Use the repository root and the project Python environment. The benchmark needs the [local 2017 tracking CSV](../packages/tracking/README.md#how-accuracy-is-measured). These eight targeted test modules passed **71 tests** covering scoring, resampling, replay estimates, ball filtering, recovery and geometry. They check software behavior on fixtures.

```bash
export PYTHONPATH=packages/tracking
.venv/bin/python -m gridiron_tracking.bench ablation \
  --csv data/bdb2017/tracking_gameId_2017090700.csv --plays 8
.venv/bin/python -m pytest -q -p no:cacheprovider \
  packages/tracking/tests/test_{scorer,roundtrip,automatic_tracking,identity_observations,replay_stability,ball_consistency,reacquisition,verify}.py
```

With the desktop service running, the following read-only check compares the current exporter against the installed results. Upload names and job history depend on the local library. The four examples also work from their committed raw files without the service.

```bash
PYTHONPATH=packages/tracking .venv/bin/python - <<'PY'
import json
from pathlib import Path
from urllib.request import urlopen
from gridiron_tracking.contract import PlayTrack
from gridiron_tracking.video_play import play_json

def get(path):
    with urlopen("http://localhost:8000" + path, timeout=10) as response:
        return json.load(response)

print(get("/desktop/status")["version"])
for job in get("/video/jobs")["jobs"]:
    if job.get("finished"):
        print(job["id"], job["state"], round(job["finished"] - job["started"], 2))
for group, key in [("examples", "name"), ("clips", "clip")]:
    for entry in get("/video/" + group)[group]:
        if not entry.get("hasTrack", True):
            continue
        name = entry[key]
        base = f"/video/{group}/{name}"
        raw = (json.loads(Path(f"docs/examples/{name}.track.json").read_text())
               if group == "examples" else get(base + "/track/raw"))
        live = get(base + "/tracking")
        local = play_json(PlayTrack.from_json(raw))
        frames = live["frames"]
        q = live["trackingQuality"]
        rows = [p for f in frames for p in f["players"]]
        print(name, sum(p["observed"] for p in rows), len(rows),
              q["analysisBallFrames"], q["replayBallFrames"],
              live["provenance"]["ball"].get("visible_source_frames"),
              frames == local["frames"], q == local["trackingQuality"])
PY
```

For the operator comparison, map the review's `passerId` and `receiverId` to the corresponding fields in `meta.automatic_pass`. Use `(original_frame - 1672) / fps_in` to select the closest raw `t`. Measure Euclidean distance from the anchor's `field` point, skipping missing raw IDs. To repeat the display check, look up that same track's `nflId` and reverse the mirrored replay position with `(120 - x, 53.3 - y)`.

The audit's local snapshots, per-anchor distances and test logs are in `runs/tracking-evidence/2026-12-13.SmENNH/`. They are ignored by Git. The next meaningful accuracy test needs separately labeled, unseen games with synchronized identities, visible player positions, field landmarks and ball events. It should report missed players, identity switches, event timing and calibration failures alongside distance errors and repeated cold and cached processing times.
