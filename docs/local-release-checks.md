# Hindsight local checks for phases 1–3

**December 14, 2026 · Apple M3 Pro, 18 GB · development recordings**

The combined Apple Silicon player is in `runs/finish123/Hindsight Desktop.app`.
The normal desktop installation and coaching library were left in place.
The builds share the normal local service port. A previously running service
will continue to serve the older version until restarted. The benchmarks
started isolated services and fresh libraries on separate loopback ports.

The [run report](calibration/visibility/phase-1-3-local.json) includes build
hashes, failed attempts, source timestamps and camera return times. The
[build plan](hindsight-build-plan.md) defines the targets. No independent
game or coaching staff participated in this run.

## 1 · Tracking and reliability

| Check | Result | Interpretation |
|---|---|---|
| Distinct visible players | 260/268 (97.0%), three unmatched tracks and no team conflicts | Two development excerpts, eight marked frames each |
| Continuity | 95/96 same-person links (99.0%) | One disputed link remains scored as changed |
| Readable jerseys | 4/15 (26.7%), 11 abstentions, zero wrong confirmations, two unreadable marks outside the denominator | Below the 90% goal. The sample was prepared during debugging |
| SF passer and receiver, short cut | 14/14 within a yard, worst 0.934 yd | Comparison with manually reviewed points on the same development play |
| SF passer and receiver, longer cut | 12/14 within a yard, two missing, worst measured error 0.679 yd | Two receiver positions cannot be measured reliably |

The camera benchmark runs separately. This scanner comparison across its
11 inputs removed two of 41 original candidate windows and preserved every
other source range. The rejected shots were a referee announcement in
Northwestern and a close-up between plays in Oregon. Neither count measures
the number of plays the scanner missed. The final short-upload rule applies
only when one wide, continuous shot fills a two-to-four-second recording.
It rescued the 2.4-second Oregon upload that previously had no field shot.

**Traffic.** At Oregon frame 306 the detector proposed a single merged
silhouette and two smaller boxes. Distinct kits and positions on both sides
supported separating the two players. Six of the eight remaining missed
marks have no unique detector match. Two had an unmatched proposal. Their
coordinates are in the report. The label `light-9` at frame 162 appears to
follow the player later labeled `light-5` at 258. A second player enters
before 306. Keep the original annotations and have a second reviewer check
the sequence before changing the score.

**Field position.** A short handoff between a blocker and the SF passer
produced a 2.62 yd error in the half-precision detector trial. The tracker
now reassigns only the clearly supported part of that sequence. On the
longer cut, the receiver overlaps the passer near frame 1695. Around 1710
another player obscures his legs. The old projection put his feet at the
bottom of his visible torso, 1.76 yd from the reference. The tracker keeps
the source box for identity, records the obstruction and withholds that
field measurement. The replay labels the interpolated position. Camera
alignment warnings also pause model suggestions while retaining replay.

**Speed and failures.** The Mac was in low power mode on battery with
other work running. The SF excerpt took 48.76 s to reach replay during
concurrent builds and 31.60 s on a subsequent upload. The 6.21 s Oregon
excerpt took 18.20 s on that run. On the last three-file check the SF
excerpt reached replay in 26.71 s and Oregon in 18.95 s. Verified split
view took 27.08 s and 19.27 s respectively. The six-second test missed
its ten-second goal.
The first long SF run in that batch encountered a SQLite read error with
less than 400 MB free. Duplicate benchmark recordings were verified by
SHA-256 and stored as separate copy-on-write files. Progress polling now
retries a transient read twice, reports persistent storage errors and never
restarts the upload. On a fresh rerun the longer SF upload opened its first frame in 0.427 s,
made a first play available in 67.39 s and opened split view in 243.96 s.
The player verified all seven shots. Shots 1 and 3 had film tracking only.
Shots 2, 4, 5, 6 and 7 reached 3D. Only 4 and 5 cleared model checks.
An AC benchmark without competing analysis and an unseen complete game
are still needed for a speed claim.

The report groups trials by build hash. The first trial is named `upload`.
The batch named `final` includes the interrupted SF run. The scanner update
is included in `retry` and `recheck`. The shipped local app in `smoke`
adds the progress-read fix to the build used for `recheck`. An archive
comparison confirmed that only the API video module changed within the
three Python packages. The app passed a fresh 2.4-second upload, including
synchronized playback. The first frame took 0.607 s, above the target.

## 2 · Replay at coaching speed

The player smooths changes of direction between measured samples without
overshooting the endpoints. Jumps load before takeoff and compress on
landing. In **Tracking info**, choose **Hide estimated players** to show
only players with observed positions. Gap loops still open on original film.

Unity checked 115 plays, 90 tackles, 55 receptions and 9,038 paired block
samples. Rig tests covered planting, sprinting, shuffling, jumping, possession,
falling and reverse seeks. The longest gaps between receiver sightings
after arrival remain 0.90 s and 1.80 s on the two SF cuts. Position between
sightings, the finish and body mechanics are inferred. A coach still needs
to compare landmarks, spacing and movement at full speed, quarter speed
and frame step on unfamiliar plays.

## 3 · Meetings and recovery

A dedicated offline test player saved three reps with questions and notes,
round-tripped CSV, exported a backup, restored into an empty library and
reopened it in a third process. It retained the order, tags, frame bounds
and notes. The Unity data checks also exercised 50 CSV rows, repeated
player numbers, optional angles and unknown columns.

The primary was a wide VP9 shot from the SF recording. The alternate was
a field-level slow-motion replay of that same tackle from the broadcast,
encoded locally as H.264. The test manually aligned frames 2918–2950 on A
to source frames 3492–3596 on B. Nine paused returns displayed the exact
starting frame within 16–19 ms, below the previous 850 ms check. These
times cover the return to the retained decoder. They exclude the first
open of the other camera. The test covers a second viewpoint in one
broadcast and recovery on this computer. It does not validate independently
recorded camera clocks or migration to another Mac.

The full Python suite passed 837 tests. After adding two storage-error
tests, the focused API, jersey audit and pilot suite passed all 57 tests.
The Mac build passed local ad hoc code signature verification.

## Repeat the checks locally

From the repository root, use the following commands with the pinned local
media. The meeting script builds a dedicated test player. It creates a new
directory under `runs` and keeps private copies of the teaching footage.
Allow space for the copies and Unity build. Use a separate library for
each new upload run.

```sh
.venv/bin/python -m scripts.audit_jerseys runs/finish123/recheck
bash scripts/verify_meeting_player.sh "runs/finish123/Hindsight Desktop.app"
```

The [pilot worksheet](calibration/meeting-pilot.csv) and
[scoring instructions](coaching-workflows.md#score-the-timed-exercise-locally)
are ready for five unseen moments per tool, per coach. Keep each full game
and all its angles together in the evaluation split. Record whether the
coach can distinguish an observation from an estimate and can recover an
interrupted session. Independent recovery and 25% less median preparation
time with no loss of work remain unverified.
