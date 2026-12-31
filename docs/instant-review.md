# Film review and background tracking

Measured December 13, 2026 on an Apple M3 Pro Mac with 18 GB of memory.

See the [cross-game benchmark](pipeline-validation.md) for the current
11-recording check. The results below describe individual development
recordings. No held-out games have been scored.

## Long recordings and contact · December 13, 2026

The local Apple Silicon build used AC power. The desktop benchmark supplies
the original path after file selection, calls the Unity upload handler, waits
for decoded footage, seeks during tracking and checks synchronized playback.
The benchmark verifies the local file hash. Timing excludes launch, the picker,
optional exports and the subsequent check of every candidate. The
[measurement file](calibration/visibility/contact-and-long-film.json)
includes stage timings, checks for every shot, observation gaps and output
fingerprints. Use the [desktop benchmark](../scripts/benchmark_desktop_upload.py)
with `--verify-shots` and a new directory to repeat the player checks.

| Recording | First frame | First 3D replay | Queue finished | Synchronized split |
|---|---:|---:|---:|---:|
| Three-minute highlights, previous build on battery | 0.308 s | 78.896 s | 148.701 s | 149.432 s |
| Same recording, fresh library | 0.283 s | 33.796 s | 127.565 s | 128.315 s |
| Same recording, installed app and existing library | 0.233 s | 35.701 s | 126.632 s | 127.446 s |
| SF/SEA, 9.676 s | 0.302 s | 14.669 s | 14.669 s | 16.429 s |
| Oregon/WSU, 6.206 s | 0.164 s | 9.348 s | 9.348 s | 9.539 s |

The last run was a new upload in the regular local library. The recording
was absent before this run. Both full uploads computed every detection
from scratch on the first attempt. All five 3D replays had identical
roster, frame, image box, pass, ball and snap fingerprints across runs.
The original source and all five pre-existing video and tracking files
passed SHA-256 checks. In **Videos**, open **nfl_sf_sea.mp4 · Play 4**
and choose **Finish\*** for the receiver sequence at 60.89 s.

**Seven candidate shots, five 3D replays, two film-only views.** The
earlier build delivered three 3D replays. Seven is the number of qualifying
camera shots in this highlight file. It does not measure all plays in a
game. The scanner still selects up to 20 seconds per shot. A field replay
does not establish correct identities or eligibility for suggested plays.

| Shot | What opened in the app | Evidence and limits |
|---|---|---|
| 1 | Film only | Tight shot. The follow tool found 15 short person tracks. |
| 2 | 3D | Recovered the field through the kickoff pan. Nine measurable paint checks passed, two were inconclusive. The false pass disappeared. The motion-based snap estimate is unreliable on a kickoff. |
| 3 | Film only | Low end-zone angle. The follow tool found 24 short person tracks. |
| 4 | 3D and model review | Automatic pass and estimated two-defender finish. 12 of 14 reviewed role positions were within one yard. One was unavailable and the largest error was 1.73 yd. |
| 5 | 3D and model review | Removing the stripe between digits recovered the midfield 50. Five paint checks passed before the zoom, six were inconclusive later. Three weak motion steps at the tail. |
| 6 and 7 | 3D | Replay only. Shot 7 lacks a reliable snap. |

The film-only views have detections at all 56 and 36 sampled instants,
respectively. These are local person tracks and can include officials or
sideline personnel. Their counts do not measure unique athletes or recall.
Two shots had enough evidence for a model review.

The fresh scan took 11.29 s. The queue starts with a clear wide view and
keeps chronological IDs. Detection was still the largest cumulative stage
at 46.1 s, followed by identity association at 19.3 s, additional camera
work at 14.3 s and jersey recognition at 11.6 s. Camera work overlaps
detection. Changing power conditions and scheduling both affect timings.

### Marked players and contact

| Development clip | Visible marks matched | Extra boxes | Same-person links |
|---|---:|---:|---:|
| SF/SEA | 120/123 | 1 | 34/34 |
| Oregon/WSU | 139/145 | 2 | 61/62 |
| Combined | 259/268 (96.6%) | 3 | 95/96 (99.0%) |

Each short clip has eight manually marked frames. No matched team labels
conflicted. One Oregon occupant changed between marks and remains an error.
These numbers cannot establish accuracy on the full recording or unseen
games. The jersey-reading target needs its own independently labeled set.

In the short SF cut the receiver was observed at frames 243 and 270. The
second box scored only 0.056 at the detector. Kit continuity through the
overlap, the opponent and uniqueness checks supported reassociation. The
intervening positions remain estimates. In the long cut the receiver's
last and next observations were frames 1816 and 1870. Their 1.80 s
separation makes the finish uncertain. Both replays mark the tackle as
inferred around the same source moment. The short cut had all 14 reviewed
passer and receiver positions within a yard. Keep the long cut's two
misses in its separate denominator.

### Meeting verification

A dedicated Unity check saved three teaching loops from shots 4–6, entered
prompts and notes, filtered tags, round-tripped the CSV, verified and
restored a local backup, then reopened it. The second file was a matching
excerpt of the same camera, aligned by 1,575 source frames. Switching back
missed a fixed 0.85 s check on one relaunch. Three further relaunches
passed both directions and played all three reps. Independent cameras,
staff time savings and recovery on another Mac remain untested.

## Earlier local Mac build for phases 1–3

**Film is usable before the tracker finishes.** These are wall times on battery
power in the packaged Apple Silicon app. I used the desktop player's upload
handler with an original file path, a fresh service, installed local models
and an empty library each time. The harness supplies the path after the file
picker, verifies the saved file hash, seeks while analysis is running, then
opens split view and checks the displayed frame against the replay clock.
It excludes application launch, file selection and optional movie exports.
The [measurement file](calibration/visibility/local-phases.json) includes
stage times, original and output fingerprints, failed shots and repeat runs.

| Original file | First picture | Replay ready | Synchronized split | Matched visible marks | Unmatched tracks |
|---|---:|---:|---:|---:|---:|
| Oregon / WSU, 6.206 s | 0.180 s | 9.048 s | 9.219 s | 139/145 (95.9%) | 2 |
| SF / SEA, 9.676 s | 0.196 s | 16.130 s | 16.353 s | 119/123 (96.7%) | 1 |

The table shows the final build. The five runs per file include four earlier
runs from this local development cycle. The final timings include concurrent
test activity. Across all five runs the median and nearest-rank 90th percentile
for synchronized playback were 8.74 and 9.22 seconds on Oregon, 16.08 and
18.60 seconds on SF. With five samples, that percentile is the slowest run.
All five runs per file had identical hashes for roster, positions, source
boxes, snap, pass and ball observations. The final service startup times
were 3.05 and 4.13 seconds. The previous preview took 12.92 and 20.19 seconds
through split view on AC power. Conditions differed across previews.

### How much to trust

- **Visible coverage was 258/268 (96.3%).** Each clip has eight hand-marked
  frames. Marks can represent the same athlete across frames. A distinct
  source box had to match each mark. The detector found 262, the tracker
  retained 258, and three extra tracked boxes had no matching mark. No
  matched team labels conflicted. The visible denominator excludes players
  off camera and ambiguous marks. These two development clips cannot establish
  full-game accuracy.
- **Identity continuity was 94/96 (97.92%).** SF retained 33/34 reviewed
  links and lost the receiver during contact. Oregon retained 61/62 with
  one disputed player change. Both errors count toward the 98% target.
  [Inspect the ten misses and the disputed switch](#review-missed-players-offline).
- **The short SF pass** had 14/14 reviewed role positions within one yard,
  with a 0.247-yard median error and a 0.918-yard maximum. Snap, release
  and arrival were early by one, six and one source frames. Six accepted ball
  sightings supported the pass. Oregon had no accepted ball sightings.
- **Two jersey reads** cleared the automatic threshold across both clips.
  They need independent confirmation. No complete human-labeled denominator
  exists for readable jerseys, so the 90% goal remains unverified.

### Full recording

I uploaded the entire unmodified 180.01-second SF / SEA broadcast excerpt
(1080p VP9 in MP4). This recording includes the short pass above. It is a
highlights sequence with cuts, close-ups and a kickoff. No complete game
or independently marked denominator of visible players is available for it.

The original opened in **0.308 s**. The scan took
16.18 s. The first playable track appeared at **78.90 s**.
The queue finished at 148.70 s and the harness then
opened synchronized replay at **149.43 s**. The local service took
3.06 s to start separately. Three of seven candidate
shots produced playable tracks. These counts measure shot processing,
independently of player coverage. The app lets coaches open a finished play
before the queue completes.

| Candidate | Start in film | Processing time | Outcome |
|---|---:|---:|---|
| 1 | 0.00 s | 4.42 s | No verified field fit |
| 2 | 5.57 s | 25.98 s | Kickoff withheld after camera drift |
| 3 | 21.29 s | 5.99 s | No verified field fit |
| 4 | 49.08 s | 24.29 s | Replay and spatial review, pass unresolved |
| 5 | 86.72 s | 29.70 s | No verified field fit |
| 6 | 128.26 s | 22.92 s | Replay only |
| 7 | 146.21 s | 16.42 s | Replay only |

The three playable tracks averaged 14.34, 15.02 and 12.15 observed players
per sample in recording order. These counts include camera exits and
occlusion effects. There is no independent count of how many players were
visible across this entire recording. Field verification is the main
remaining bottleneck. On candidate 5 alone the calibration stage took
18.82 seconds and still could not place the play on the field.

The initial run exposed a native VP9 decoder error and stalled on a large
local model while calibrating the first close-up. I stopped that attempt.
The player now uses a local FFmpeg fallback and keeps the original for
analysis. The multi-shot queue can move past unverified geometry. A coach
can request the deeper search from **Videos → Analyze** for that clip.

On an intermediate run the fourth shot got college geometry and the median
position error on 12 available passer and receiver marks was 5.106 yards.
Checking both hash rows and excluding logo fragments from the number row
restored the NFL layout. The longer window still lost automatic role
assignment. **0 of the 14 reviewed role positions could be scored** in this
version of the full-recording replay. The spatial view cannot establish who
threw or received the ball. Recheck the original before grading.

An intermediate build also proposed a pass during the kickoff return. Five
of eleven field checks failed. The final build withheld that reconstruction
because the checks bracketing the apparent pass disagreed with the camera
fit. The first available replay therefore arrives later than in that build.
The measurements include the unsuccessful attempts and the rejected shot.

### Where time goes

The final short runs spent 4.61 seconds on Oregon and 8.00 on SF for detection
and the remaining field calibration work combined. Matching identities took
0.87 and 1.68 seconds. Jersey reading took another 1.47 and 2.37. Detector
weights stay in memory across plays. Detection runs on sampled frames while
the camera tracker follows every source frame. The local service runs motion
work concurrently and batches field fits. The first optional movie export
still has to render the video.

### Replay and offline meetings

An instrumented Mac player preserved the paused time and loop when switching
from film to split view. The cut, line play, arrival and contact timestamps
were checked in sideline, overhead, follow and player views, with reverse
frame steps. Over a five-second SF segment the 90th percentile interval
between rendered frames was 17.15 ms at normal speed and 17.01 ms at quarter
speed. The tracked roster had 22 players. Reconstructed poses
remain estimates. The actual film tackle and a paired block were **not**
recovered on this clip. Contact checks across 115 recorded plays
included 90 tackles, 55 receptions and 9,038 reciprocal block samples.
A coach still needs to compare the motion with game footage.

A local test saved three ranges, reordered and filtered them, ran a CSV round
trip, saved a question and answer, switched cameras, exported and restored
the meeting, and played the sequence after a restart without the service.
A jersey correction survived reanalysis and undo. A second recording from a
different game exercised offset and drift controls. Validation with two real
views of the same play and a timed staff pilot remain open. See the
[meeting guide](meeting-review.md) and [build plan](hindsight-build-plan.md).

## Previous Mac desktop preview

The [desktop report](calibration/visibility/desktop-sprint.json) includes fresh
uploads on this Mac. Every run started a new packaged service with an empty
library and installed model weights. The desktop timing starts when the
Unity upload handler receives the original file path. It excludes launch
and time spent choosing a file. The test waits for a decoded frame while
analysis is active, seeks to two seconds, opens the finished replay in split
view and checks synchronization. It verifies the saved upload byte for byte.
The command supplies the path in place of the native file picker.

| Fresh upload on AC power | First picture | Replay ready | Synced split view | Visible players matched, previous → current |
|---|---:|---:|---:|---:|
| SF / SEA, 9.676 s | 0.229 s | 19.948 s | 20.189 s | 105 → 114 of 123 (92.7%) |
| Oregon / WSU, 6.206 s | 0.164 s | 12.746 s | 12.921 s | 123 → 136 of 145 (93.8%) |
| SF / SEA, second fresh upload | 0.180 s | 19.382 s | 19.606 s | 105 → 114 of 123 (92.7%) |

The SF / SEA runs produced identical hashes for every replay frame, player
box assignment, roster, snap, pass and ball sighting. All three runs opened
split view at 2.002 seconds. The separate local service startup took 9.11 s
on the first run and about 3.1 s on the other two.

An earlier instrumented SF / SEA upload on this Mac took 57.204 s to
reach replay ready with the previous packaged service. The older 122.77 s
measurement below covers the background job alone. Power state, startup and
the actions performed during review vary. These are development clips, with
no full-game benchmark or independent validation on other programs.

Detection and camera registration together accounted for 10.09 s of the
19.33 s SF / SEA job and 7.51 s of the 12.17 s Oregon job. SF / SEA identity
matching took another 2.38 s and jersey reading took 2.61 s. The six-second
clip still missed the ten-second target.

### Where coverage drops

Each clip has eight frames with human-marked visible torsos. The detector
covered 262 of 268 with distinct boxes. The tracker assigned 250 of 268 to
distinct tracks (93.3%). Three tracked boxes had no corresponding mark.
Neither clip reached 95%. No sampled match conflicted with the labeled
team. Across linked observations of the same athlete, 87 of 96 links
kept the same ID and nine lacked at least one observation. An Oregon ID
matched two different labeled people across a gap. Check it against the
film before relying on that track.

On SF / SEA the automatic passer and receiver were within one yard at all
14 operator marks (median 0.247 yd, largest 0.918 yd). The estimate was
one source frame early at snap, six early at release and one early at
arrival. There were six accepted ball sightings. Oregon had no accepted
ball sightings or automatic pass. Its inferred snap moved from frame 48
to frame 60 and still needs review. Neither upload confirmed a jersey number.

The app runs the smaller YOLO11s detector in batches, overlaps detection
with camera tracking and checks short gaps against observations on both sides.
Field calibration still follows camera movement between field-line searches.
The desktop can use the reconstruction before rendering optional movies.
The first request for an exported video now pays that rendering cost.

### Repeat on a new library

Use a directory that does not exist. Each invocation starts a new instance
of the packaged Mac player and its service on a dedicated local port.

```sh
.venv/bin/python scripts/benchmark_desktop_upload.py \
  "runs/demo/Hindsight Desktop.app" "$VIDEO" runs/new-upload
```

The player and server logs and `benchmark.json` stay in that folder.
For the SF / SEA excerpt starting at source frame 1575, check the raw roles
against the [operator's marks](calibration/nfl_sf_sea-review.json).

```sh
.venv/bin/python scripts/audit_pass_positions.py \
  runs/new-upload/runs/upload_*/track.json \
  docs/calibration/nfl_sf_sea-review.json --offset 1575
```

Use the [visibility audit](#reproduce-the-check) separately. Match the file
hash and use the same labels on each version. Displayed estimates do not count
as detections. Only the marked frames support a claim about visible coverage.

## What a coach can do immediately

Choose **Upload video**. The desktop viewer opens the local recording as the
service copies and analyzes it. Step original frames, draw, loop a sequence,
play at quarter speed or save a timestamped note. The original stays available
when analysis runs into a problem. **Videos → Video uploads → Watch original**
reopens saved footage. Open the reconstructed replay when ready. The viewer
keeps the current moment and loop when they fit in that play.

The web review desk also starts with local footage. Playback depends on the
browser supporting the file's codec. Notes belong to the current browser and
video ID. Keep the tab open until the upload is accepted. Desktop notes live
on this device separately from browser notes.

## Earlier runs for comparison

In an earlier instrumented Unity build a new Oregon upload showed the first decoded
frame **0.270 s** after file selection with the job active. Seeking to 1.802 s,
stepping to 1.818 s at 59.94 fps, saving a note and looping all worked. Tracking
finished in 47.3 s in this integration run. Playback stayed paused at 2.002 s.
Opening split view preserved that time, the pause and the loop. This measures a
local file in an already open app. App launch and first-time model setup are
separate. The final tracker benchmarks below were separate uploads.

## Powered comparison

This earlier experiment used the previous detector and export settings.

I reran the same two MP4 uploads on AC power with separate empty data directories
and the same YOLO11x weights. In the original schedule the detector finished
the entire play before camera calibration started. In the new one, a separate
decoder feeds the detector while the camera solver waits only for the nearest
player mask it needs. The vision model fallback waits for detection to finish
so both large models do not compete for device memory.

| Original file | Sequential service | Concurrent service | Less time | Visible matches in both |
|---|---:|---:|---:|---:|
| Oregon / WSU | 29.31 s | 21.22 s | 27.6% | 123 / 145 |
| SF / SEA | 54.68 s | 39.30 s | 28.1% | 105 / 123 |

These were source-service jobs, one upload per file per configuration. The
[machine-readable comparison](calibration/visibility/powered-comparison.json)
includes hashes of the input videos and of each roster, every output frame,
source player box assignment, snap, ball sighting and automatic pass. Those
values were identical on both clips. The known identity changes remained.
These jobs measure a speed improvement on two inputs. They do not establish
average processing time or higher accuracy.

The packaged Mac service also processed both original files, in 25.69 s and
122.77 s respectively. Its measured outputs matched the powered source runs.
The slower packaged NFL job spent 34.4 s detecting and mapping, 23.6 s on
formation, identity and jerseys, and 42.5 s rendering, exporting and creating
previews. A repeat of the NFL file in a new packaged service with empty
storage took 67.83 s and returned the same measured outputs. Detection and
mapping accounted for 41.05 s on that repeat. These times vary substantially
between runs, even on AC power. Further profiling is needed before predicting
an institution's turnaround.

With concurrent scheduling, `stageSeconds.detection` includes elapsed detector
time and `stageSeconds.calibration` is the remaining combined wall time after
subtracting that interval. Sum them to compare the pair across versions.
Time spent inside overlapping work cannot be inferred from either alone.

## Earlier fresh uploads

The test sent original MP4 bytes through the normal multipart upload endpoint
to an isolated local API. Both files went through shot discovery, player detection,
registration, tracking, ball analysis, video rendering, export and replay loading.
The service started with an empty data directory and installed model weights.
The second job used the same service process. Neither job reused clip artifacts.

| Measured interval | Oregon / WSU | SF / SEA |
|---|---:|---:|
| Source | 6.206 s, 720p, 59.94 fps | 9.676 s, 1080p, 29.97 fps |
| Upload acknowledgement | 0.133 s | 0.087 s |
| **Background job** | **43.84 s** | **295.26 s** |
| Scan and decode | 1.20 s | 1.94 s |
| Player detection | 17.96 s | 24.24 s |
| Field registration | 12.83 s | 144.14 s |
| Formation and identity association | 1.23 s | 28.92 s |
| Jersey number reads | 2.59 s | 28.96 s |
| Verification and ball | 3.26 s | 28.45 s |
| Render, export, previews and replay loading | 4.58 s | 37.89 s |

Job times use the service's finish and start timestamps. Stage times are rounded.
The Mac reported a final battery warning at **2% during the SF / SEA job**.
Camera motion alone took 83.6 s there. A previous development run took 16.7 s
for that step on the same footage. Treat the second measurement as a slow run.
Neither sample predicts a game or a season. No full-game benchmark was run.

The earlier [completed Oregon job](tracking-evidence.md) took 1,380.86 s.
The new job was **31.5 times faster** on this clip. To locate the bottlenecks
we also started the old path from scratch. Detection took 100.0 s and field
registration took 281.9 s, including 135.5 s for the first field fit. The
first 12 forward segmentation samples spanned another 146.5 s from the first
reported sample to the twelfth. We stopped that diagnostic run there. Some
profiling work overlapped, so those stage timings describe the diagnostic
run only. The historical comparison uses the completed job.

The default worker now detects at up to 10 Hz on the original camera clock.
It uses every source frame for camera motion and checks painted lines about
four times per second. Temporal yard-number reads, gaps between yard lines
and two rows of hash marks help position receivers near the boundary. The
tracker associates distinct person detections using image motion, field motion
and uniform color. It can recover a short gap with a real unused detection
when the neighboring observations agree. Optical flow alone never creates a
source observation. SAM 2 remains available through the [API](video-analysis-api.md).

## What the earlier coverage numbers mean

| Measure | Oregon / WSU | SF / SEA |
|---|---:|---:|
| Earlier visible-player matches | 111/145 (76.6%) | 108/122 (88.5%) |
| **New visible-player matches** | **123/145 (84.8%)** | **105/123 (85.4%)** |
| Visible players with any detector box | 140/145 (96.6%) | 114/123 (92.7%) |
| Clear visible players across eight sampled frames | 145/176 (82.4%) | 123/176 (69.9%) |
| Earlier replay samples with tracking support | 837/1,178 (71.1%) | 1,344/2,134 (63.0%) |
| New replay samples with tracking support | 956/1,302 (73.4%) | 1,347/2,134 (63.1%) |
| New retained roster | 21 players | 22 players |
| Supported samples using all 22 slots | 956/1,364 (70.1%) | 1,347/2,134 (63.1%) |

The visible-player check counts how many manually marked upper torsos fall
inside distinct tracked boxes. We marked eight spread-out source frames per
clip, excluding ambiguous fragments. The earlier and new sample grids differ
by one source frame. We reviewed the corresponding frames for both grids.
These development clips were used for tuning. The numbers are descriptive,
with no claim of general accuracy. The NFL sample lost three matches and
included one additional visible player. Its final two frames had just six
and five clearly visible players. No tracking method can directly observe
all 22 through that crop.

The separate replay measure counts the API's `observed` flag across every
retained player at every replay tick. It allows short interpolation between
nearby source observations up to 0.25 s apart. Display-only estimates are
excluded. The Oregon roster grew from 19 to 21, so the denominator changed.

**Identity is still the main risk.** The sample found three team conflicts on
Oregon and two on SF / SEA, plus one and two unmatched tracked boxes respectively.
For recurring manually named subjects, Oregon had 46 consistent links, two
changed links and 14 missing links. SF / SEA had 29 consistent, two changed
and three missing. In particular, a receiver track crossed onto the passer
near source frame 126 and returned to the receiver by 162. Check the original
before assigning a grade. Neither upload produced a confirmed jersey number.

On the [manually reviewed SF / SEA pass](calibration/nfl_sf_sea-review.json),
the new tracker supplied all 14 reviewed passer and receiver positions. The
median distance was **0.33 yd**, the largest **1.01 yd**, and 13 were within
one yard. Roles came from the automatic pass association, using the nearest
10 Hz sample after subtracting the 1,575-frame source offset. The inferred
snap, throw and arrival were 1, 5 and 1 source frames early respectively.
This is a check of two subjects on one pass. A good endpoint match can coexist
with an identity switch elsewhere. The ball had six accepted source sightings
on SF / SEA and zero on Oregon. A reconstructed ball position can come from
a possession estimate.

## Reproduce the check

Use the original local files. The repository includes the [manual point
labels](calibration/visibility/) and source hashes, without the video. Each
new upload receives a different ID. Send one file to an isolated service,
read the returned job ID and poll until completion.

```sh
curl -F "file=@$VIDEO" "$API/video/uploads"
curl "$API/video/jobs/$JOB_ID"
python scripts/audit_tracking_visibility.py "$RUN/track.json" \
  docs/calibration/visibility/or-fast-labels.json \
  --source "$VIDEO" --detections "$RUN"/boxes-*.json
```

Use `sf-fast-labels.json` for SF / SEA and the corresponding files without
`fast-` for the earlier grid. Choose the single matching detector cache.
The job result contains `scanSeconds` and each play contains `stageSeconds`.
On this machine the isolated measurements, QA screenshots and original logs
are in `runs/fast-review/`. The user's saved analyses were left unchanged.

### Review missed players offline

For the two local benchmark folders, build one page that opens the original
recordings at each missing mark or suspected identity change.

```sh
.venv/bin/python -m scripts.build_identity_review runs/local/nfl5 \
  --also runs/local/or5 --misses --output runs/local/tracking-review.html
```

Open the HTML file beside the two folders. It uses the existing recordings
and needs no service. Select **Marked frame** to see the gold ring on the
human mark. Review each torso separately when several athletes share a frame.
Use **Loop**, the frame buttons or the left and right keys. A shared box
means the detector covered a point but could not give it a distinct box
in the one-to-one assignment. A detector hit can also be a duplicate
proposal. Check that there really is a separate player before counting it.
Decisions stay in browser storage when available. Export them to keep a
copy. This is a diagnostic for labeled clips, separate from the Unity
correction controls. It changes neither the annotations nor the tracker.

### Compare changes and inspect disputed identities

Use separate local data folders with installed weights and identical source
files for the two runs. Set `HINDSIGHT_SERIAL_TRACKING=1` when starting the
first service. Leave it unset in the second. Keep retries and reprocessed clips
out of these folders. Stop the services after their jobs finish. Run the
following from the project root, using folders with the job database, uploads
and raw track files.

```sh
.venv/bin/python -m scripts.compare_tracking_runs "$BEFORE" "$AFTER" --output comparison.json
.venv/bin/python -m scripts.build_identity_review "$AFTER"
```

The comparison exits with status 1 for changed measured outputs and status 2
for invalid inputs. It compares all output frames even when labels are absent.
Only uploads with matching human annotations receive visible-player scores.

The second command generates `identity-review.html` next to the local
`uploads` folder. Open that page in a browser with MP4 support. Select a flagged
interval, use the two time buttons to jump between annotated frames or loop
the crossing at half speed. The paused box requires a direct observation on
that frame. The moving outline uses the nearest sample within half a detector
interval. Mark **Same player**, **ID switched** or **Unclear** and export the
decisions as JSON. The page examines reviewed labels, so it cannot flag new
unlabeled video on its own. It does not rewrite any tracks or grades.
