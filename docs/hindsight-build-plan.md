# Hindsight build plan

**First release goal** — A position coach opens Friday's recording, saves three teaching reps, checks an athlete through traffic, and reopens the session offline for Saturday's meeting. The coach can finish the meeting even if reconstruction fails.

## Local checks · December 14, 2026

The [phase 1–3 results](local-release-checks.md) cover the combined desktop
build. The [machine-readable report](calibration/visibility/phase-1-3-local.json)
preserves misses, alternative camera timings and interrupted runs. Tracking
and staff acceptance remain open.

| Phase | Combined local result | Remaining checks |
|---|---|---|
| 1 · Tracking | 260/268 visible marks and 95/96 identity links. All 14 short SF role positions landed within one yard. The longer cut has 12 within one yard and two withheld. | 4/15 readable numbers confirmed. Review eight missed marks and one disputed link. Check speed on AC and score an unseen complete game. |
| 2 · Replay | Smoother cuts and jump landings, with a switch to hide estimated players. The player opened all seven SF highlights, five in 3D and two on film only. | Verify movement and landmarks on held-out plays with coaches. Contact and the receiver's movement through gaps remain inferred. |
| 3 · Meetings | Nine frame-accurate returns from an alternate broadcast camera. Three reps, prompts, tags and notes survived export, recovery and offline relaunch on the same Mac. | Check a pair of independent camera files and recovery on another Mac. Run the [timed staff pilot](coaching-workflows.md#score-the-timed-exercise-locally). |

The [latest local upload check](pipeline-validation.md) mapped 75.0% of the original 297 seconds, up from 61.7%. Across 33 highlight candidates the app produced 26 replays. 9 qualified for analysis. The 11 jobs totaled 8m 10s on battery, previously 10m 43s. Player visibility and labeled identity continuity held steady. Remaining work includes missing camera intervals, player observations in traffic, reliable jersey and ball evidence, and independent testing. The [full measurements](calibration/film-set-review6-results.json) preserve both the gains and the lost analysis window.

**Situational review.** The [automatic local check](film-situations.md) includes a broadcast scoreboard read, a field spot estimate and a jump to a tracked defender on the original recording. Coaches can [correct the situation](film-review.md#review-the-game-situation) and preserve it with a saved rep. Verify the proposed adjustments with staff against their playbook and test unseen graphic layouts.

## Earlier benchmark · December 13, 2026

**Cross-game check.** The local app completed 11 fresh uploads without a
timeout. On the three longer highlights files, 18 of 35 candidates reached
3D and seven qualified for analysis. The earlier build produced six of 23
and two respectively. Saved camera projections cover 56.9% of the same
297 seconds, up from 32.1%. The three jobs took 474 seconds combined, up
from 303. The identity results below cover two short development clips.
Use the [cross-game benchmark](pipeline-validation.md) before promoting
tracking changes. Keep every cut and angle of a game in the same split.

The Apple Silicon app now opens all seven candidates in the three-minute
SF/SEA recording. Five have synchronized 3D replay, up from three. The two
close-ups support following people directly on the original film. Only two
of the five field replays qualified for model review. **The local workflow
is implemented. Independent acceptance is still open.** See the
[measurements and limitations](instant-review.md).

| Phase | Verified locally | What remains |
|---|---|---|
| 1 · Tracking | In a fresh library, first picture in 0.16–0.30 s. The 6.21 s and 9.68 s clips reached synchronized playback in 9.54 s and 16.43 s. 259/268 visible marks matched and 95/96 identity links held. The first replay took 33.80 s in the empty library and 35.70 s on the repeat upload in the regular library. | One Oregon identity change. The long SF cut had one missing role position and one 1.73 yd error. Measure jersey recognition on readable numbers and test an unseen full game. |
| 2 · Replay | Short and long SF replays both follow the receiver into the tackle and show an estimated finish. The player distinguishes observed, estimated and last-seen positions. Unity checks cover cuts, paired contact, frame stepping, reverse seeks, cameras and kit overrides. | Receiver observations are separated by 0.90 s on the short cut and 1.80 s on the long cut during contact. The pose remains inferred. Review motion and field position with staff on held-out plays. |
| 3 · Meetings | Saved three reps from the VP9 recording with prompts and notes. Tested CSV, backup verification, restore, offline reopen and switching to a synchronized H.264 excerpt. Reversible identity edits remain separate from tracking. | Verify a real second camera, an independent Mac recovery and five unseen staff exercises against the 25% preparation-time goal. One timed switch back to VP9 missed the 0.85 s check. Three subsequent relaunches passed. |

### Evidence from the earlier benchmark

1. The follow-up tracked one of nine missed marks. Review the remaining eight and the disputed Oregon identity change.
   **Tracking info** opens observed gaps as film loops. **Finish\*** jumps
   to an estimated tackle. **Review edit** resolves a held coach correction.
2. Check the camera and role evidence separately for every shot. The
   [current report](calibration/visibility/contact-and-long-film.json)
   keeps both film-only windows and missing role positions in the totals.
3. Run the [staff pilot](coaching-workflows.md) on held-out recordings. Time
   first review, three-rep preparation and meeting recovery separately.

The [film room](film-review.md) and [meeting guide](meeting-review.md)
describe the controls. The [local API](video-analysis-api.md) uses durable
per-play checkpoints, processes every qualifying candidate and selects at
most 20 seconds of each shot. The scanner can miss plays. Phases 4–6 still
need validated scouting search, held-out decision evaluation and institutional
access controls.

## Delivery order

| Phase | First working demonstration | What has to be true to move forward |
|---|---|---|
| 1. Tracking and reliability | Upload two untouched broadcasts, replay them, inspect the slow stages and find every labeled identity change | Reproducible measurements, working install, marked estimates, a correction path and held-out checks before wider rollout |
| 2. Replay realism | Compare a receiver cut, a block and a tackle with the original at full speed, quarter speed and frame step | Correct subject, time and field location through camera changes. Inferred movement is recognizable as such |
| 3. Coaching workflow | Build and reopen a three-rep playlist from a game, including a second angle and one correction | Stable play IDs, reversible edits, export and offline recovery. The meeting can run on original footage alone |
| 4. Football analysis | Find third-down pressure reps and open the exact film behind each result | Reviewed definitions, measured performance by play type, explicit unknowns and source timestamps for every claim |
| 5. Counterfactuals | Freeze before release, change receiver or timing and compare two outcomes | No future information leaks into the decision. Estimates have assumptions and uncertainty. The actual play remains intact |
| 6. Institutional deployment | An assistant prepares a meeting, a coordinator approves it, and one position group receives it | Access boundaries, revocation, export, recovery and deletion tested with two isolated test programs before real sharing |

## 1 · Make the underlying evidence reliable

**Tracking and API work** in `packages/tracking`, `apps/api` and `scripts`.

1. Establish the baseline on AC power, using fresh uploads and identical model files. Record source hash, device, resolution, frame rate, cache use, stage times, job failures, visible recall, ID changes, team conflicts and field error separately. Keep a machine-readable report for every candidate.
2. Investigate the SF/SEA passer and receiver overlap and the Oregon line traffic first. Test each association change on both plays. Flag conflicting evidence for review instead of silently extending a track. Preserve the option to use the slower segmentation path.
3. Profile the most expensive stages separately. Compare batched inference, reduced camera search area and fewer redundant OCR reads one at a time. Promote a faster path only after comparing identical source frames, passes, ID links and field coordinates. Reuse detector weights across a game within a bounded memory budget.
4. Add a review queue with a timestamp, short film loop, suspected problem and confidence. A coach can correct a number, split or relink a track, or leave it unknown. Store corrections as versioned edits against source time. Reprocessing preserves the original and asks for review when a new ID conflicts.
5. Test a real recording from ingest to final playable clip. Replace the current candidate cap with a resumable shot manifest and per-play jobs. Make the selected rep the next job, allow cancellation, retry only failed stages, and keep the rest of the game browsable.

**Measurement contract.** Treat the following as product targets. Report medians and the slowest tenth of runs on named hardware. Include queued time, unplayable clips and failures. Keep cold installs, cold clip analysis and cached reopens separate.

| Goal | Test and denominator |
|---|---|
| First frame under 0.5 s | Local selection to decoded, seekable picture in an open app, including analysis failures |
| Six seconds of film processed in under 10 s | Uncached upload to usable synchronized replay. Also report time to finish optional exports |
| At least 95% visible coverage | Distinct manually marked athletes matched by unique tracked boxes, with unmatched boxes reported alongside |
| At least 98% identity continuity | Correct links divided by all reviewed same-person links. Count missing links as misses. Report crossings and re-entry separately |
| At least 90% jersey recognition | Correct confirmed numbers divided by all human-readable numbers. Count abstentions, wrong assignments and unreadable crops separately |
| Full game within 30 minutes | Time all plays in one declared recording on a named setup. Include missed plays, failed jobs, manual work and queue time |

Use the two broadcasts for debugging. Before making performance claims, reserve entire unseen games by program and camera source. Include wide sideline, end-zone and cropped broadcast angles, rain or poor light, runs, passes, sacks and tackles. Mark play boundaries, visible torsos, cross-frame identities, readable numbers, ball events and selected field points independently of model output. Review disagreements with a second annotator. Keep the test games out of tuning.

## 2 · Make the replay useful at coaching speed

**Unity work** in `packages/replay-engine/hindsight`. Start with one paired film and replay capture per movement, then build the library.

- Fit shoulder pads, helmet, gloves, jersey panels, pants, numbers and proportions to film evidence and roster overrides. Test number readability and correct team colors against the source.
- Drive an original movement library from velocity, acceleration, plant foot and direction. Cover stance, shuffle, backpedal, sprint, cut, throw, block, contact and recovery. Constrain planted feet and hands, preserve root position, and make poses deterministic during scrubbing.
- Couple both participants for blocks and tackles. Separate contact evidence from inferred finishing motion. Do not invent a hit, gaze, catch or assignment from proximity alone.
- Capture sideline, overhead and player views at the same timestamps. Check foot sliding, intersections, scale, camera clipping, ball timing and frame pacing at 22 players. Have a coach identify the same landmark and leverage from film and replay. Fix poor camera readability before adding stadium detail.

## 3 · Turn recordings into meetings

**Film room and API work** can start with source-only clips during phase 1.

- Store recording, game and play IDs independently from each analysis run. Use source-frame boundaries for every saved range. A play may reference multiple angles, each with its own time offset. Include an adjustable sync point and drift check.
- Save in/out ranges, tags, drawing layers, position groups, notes and prompts. Filter by down, distance, formation, concept, player and result. Import an existing breakdown with column mapping and export a CSV that preserves order and IDs.
- Build ordered cut-ups, next/previous controls and an answer-before-reveal mode. Let a coach assign a rubric and grade a specific responsibility only when the staff supplied the assignment. Preserve edits offline with undo and a recoverable export.
- Test five unseen teaching moments against the staff's current method. Aim for 25% less preparation time, no lost notes, and a successful reopen after interrupting analysis. Use the [staff pilot protocol](coaching-workflows.md).

## 4 · Ground football analysis in film

**Tracking, review and search work.** Define a staff-editable vocabulary for personnel, strength, formation, motion, route family, coverage and pressure. Start with down-and-distance filters and formations, then routes, coverage and opponent tendencies. Separate coach labels, detected facts and model hypotheses. A coordinator can approve or correct each label.

Return a clip, time interval, contributing players, evidence and confidence for each answer. Show sample size and missing footage for tendencies. Decline a coverage inference when the relevant safety leaves frame. Compare predictions against independent staff labels, inspect confusion between similar calls and measure how often the system abstains. Add natural-language questions only over evidence that can be opened and inspected.

### Deferred option for Astra

This cost estimate is for future planning. The current build and next local cycle do not depend on Astra.

Keep playback, YOLO detection, field calibration, identity, corrections and
3D replay on the device. The YAML files describe training inputs. Changing
their format would leave the tracking work unchanged.

An optional trial could let a coach mark a rep, ask “When does the safety
rotate?” and get a proposed timestamp, a short reason and a link back to
the film. Ask for an explicit “out of view” when the angle hides the answer.
Start with local event times and track summaries. Only send selected frames
if the program permits external analysis and the coach opts in. The
[Responses API video tool](https://developers.openai.com/api/docs/guides/tools-video-understanding)
allows the client to serve requested frames while retaining the original
locally. The selected frames still leave the machine. The desktop preview
does not make these calls.

Estimated cost in USD at [GPT-6.3 Astra standard rates](https://developers.openai.com/api/docs/guides/latest-model?model=gpt-6.3-astra)
on December 13, 2026, assuming independent short requests for ten-second reps.

| Sample rate | One rep | Ten selected reps | 150 reps |
|---|---:|---:|---:|
| 2 frames/s | $0.089 | $0.89 | $13.30 |
| 10 frames/s | $0.347 | $3.47 | $52.08 |
| 30 frames/s | $0.994 | $9.94 | $149.04 |

Each estimate uses 404 input tokens per 768 × 432 frame before compression
from the [video guide's example](https://developers.openai.com/api/docs/guides/tools-video-understanding#estimate-cost),
500 additional input tokens and 500 total billable output tokens, including
reasoning. Multiply input by $8 per million tokens and output by $40 per
million. This assumes one read per frame, no audio and no caching. The model
can request additional reads and crops. Compression, reasoning and repeated
context change the bill. This is a budget illustration, with no measured
API latency or accuracy.

Compare local summaries alone against summaries plus frames on the same
held-out plays. Log actual usage, time to answer, timestamp error, unsupported
claims and coach edits. Stop at a per-session spend limit. Keep the original
track unchanged and let the coach approve any proposed tag.

## 5 · Compare decisions at a defined instant

**Model and replay work** in `packages/counterfactual` and the what-if API. Extend the current receiver alternatives first. Save the decision timestamp, inputs visible by that instant, model version and one changed variable. Start with target and release time, then route, alignment and blocking variants when the model supports their interactions.

Show the original beside the simulation. Distinguish a coach-drawn illustration from a model prediction. Calibrate completion probabilities and yardage ranges on held-out games. Compare with simple baselines and disclose unsupported scenarios. Test that changing later frames never changes a pre-release recommendation and that replaying an alternative never edits the original.

## 6 · Support a program safely

**Platform work.** Establish program, team, season and role ownership in the data model early. Keep local operation available. Add accounts, restricted team libraries, position-group assignments, coach approval, revocable access, and an audit history before distributing private film.

Introduce resumable uploads, storage quotas, encrypted transport and storage, isolated workers and versioned artifacts. Measure compute and storage cost per game before choosing a hosted configuration. Exercise backup restoration, interrupted sync, export, retention and deletion on synthetic programs. Test that a player cannot access staff grades, another program's footage or revoked links. Review institutional requirements with each program before onboarding.

## First two build cycles

The [desktop measurements](instant-review.md) cover the two development
broadcasts. The [film controls](film-review.md) now support local player
corrections with undo and an offline teaching playlist. A swap affects the
replay from the selected sample onward. The server retains the measured track.
The meeting export and angle controls work locally. Validation on held-out
games with a coaching staff remains open. Keep the following evidence for each build.

| Order | Work item | Evidence before closing |
|---|---|---|
| 1 | Powered rerun and automatic regression report | Per-stage times, input fingerprints, player matches and identity changes for both clips |
| 2 | Ship a self-contained Mac preview | Clean app bundle, packaged inference and upload smoke check, no dependency on the checkout for the service |
| 3 | Compare one tracking optimization | Same footage and labels, timing delta, pass endpoints and identity checks. Reject quality regressions |
| 4 | Correct one mistaken identity | Open the flagged crossing, correct it, undo it and verify it survives reanalysis |
| 5 | Save three teaching ranges | Reopen in order offline, export and recover after a canceled analysis |
| 6 | Review one cut and one tackle with a coach | Synchronized captures, specific errors to fix and documented decisions about inferred poses |

Run the [pilot](coaching-workflows.md) with a small staff and a video coordinator as soon as there is a three-rep workflow. Track minutes saved, incorrect grades, corrections per play, voluntary reuse and whether a player can explain the next rep. Use those results to reorder subsequent work.
