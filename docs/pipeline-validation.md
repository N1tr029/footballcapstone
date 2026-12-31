# Validate the upload pipeline across games

Every recording takes the same automatic route. The benchmark passes a film path to the installed player. The tracker receives no game ID, camera category, known snap, field coordinates, identity corrections or evaluation marks. No model training runs during this check. Each upload starts with an empty library.

## Calibration and contact check · December 14, 2026

The [packaged desktop results](calibration/film-set-review6-results.json) cover 11 fresh automatic uploads from eight games. The app showed film on all 11. Five uploads opened verified split view, four provided tracking on film only, and two ended with no playable shot. All are development recordings. The two excerpts overlap the longer broadcasts.

### Coverage on the same film

| Fixed windows in three broadcasts | Duration | Previous map | Current map | Current share |
|---|---:|---:|---:|---:|
| Original 23 | 297.009 s | 183.143 s | 222.609 s | 75.0% |
| Broader 35 | 372.178 s | 267.816 s | 307.283 s | 82.6% |
| Latest 33 | 364.825 s | 267.816 s | 307.283 s | 84.2% |

Mapping counts source frames with a camera projection. It cannot establish player accuracy. Of the 74.4 seconds missing on the original sample, 35.2 fall outside the scanner's current windows, 34.3 are in film-only windows, and 4.9 have no camera in an otherwise mapped replay. The original sample includes transitions and close-ups.

The new coverage came from Northwestern. The app kept all 267.816 previously mapped seconds across the current 33 shots. Replays increased from 21 to 26. Nine shots qualified for analysis, up from five. All nine passed without replay warnings.

The totals hide a loss on Northwestern shot 4, where the tracker could no longer confirm the carrier. Northwestern shots 1, 6 and 16 and Oregon shots 1 and 5 gained eligibility. On Oregon shot 5 the app uses the formation to review spacing and withholds the suspected pass. A spatial review can qualify without evidence of a pass.

### Field calibration and drift

The automatic pipeline checks cropped goal corners against field edges, hash rows and a second motion-compensated frame. A separate college end-view fit requires long horizontal stripes, repeating one-yard ticks, a three-yard try mark, end-zone paint and a second frame. Sideline corrections change the width estimate while leaving the yard line in place. With one visible edge this assumes symmetric scale about midfield. The same source frames, thresholds and model settings apply to every recording.

| Newly mapped Northwestern shot | Mapped / source frames | Median observed players per replay sample | Estimated snap |
|---|---:|---:|---:|
| 2 | 404 / 404 | 15 | 724 |
| 3 | 172 / 259 | 6 | Unknown |
| 5 | 93 / 149 | 11 | Unknown |
| 7 | 239 / 239 | 11 | Unknown |
| 14 | 276 / 276 | 13 | 5585 |

Across 13 previously marked field points, median error changed from 2.718 to 0.095 yards, worst from 3.268 to 0.602. Those points were selected to debug drift. The small measurements are limited by the precision of the manual marks. In 285 sparse paint checks, 187 passed, 4 were weak, and 94 could not be scored. 5 highlight replays carried a warning.

### Tracking, contact and ball evidence

- Across 16 marked excerpt frames the app matched 260 of 268 visible players and retained 95 of 96 same-player links. Both scores were unchanged. It confirmed 4 of 15 readable jersey marks with 0 wrong confirmations. The disputed Oregon link remains in the denominator.
- SF passer and receiver checks stayed at 14/14 within a yard on the excerpt and 12/14 on the full broadcast. Two assignments changed at frame 1702 and one detector observation was added at 1819. Uniform motion guided 16 estimated display positions in the longer cut. The two unobserved receiver marks at 1695 and 1710 remained interpolated and excluded from scoring. Their display errors were 0.250 and 0.235 yards.
- Of 26 highlight replays, 21 had a snap estimate, 3 had ball candidates, and 1 had an automatic pass association. Candidate pixels cannot establish possession or completion. The first full run produced 77 false candidates along paint in Oregon shots 6–8. Requiring a compact component with a filled center removed them on both subsequent runs. On the second run, the tracker still mistook two defenders for the passer and receiver on a different Oregon shot. The final build rejects automatic broadcast lines beyond the goal and downfield passes contradicted by pre-snap team positions. Flight IDs stay separate and conflicting frames are withheld. The decision window requires consistent observations, excludes loose balls and stops at a release. Inferred possession stays labeled.
- Replays with few observed players, unreadable jersey numbers and film-only angles remain material limits. These results do not establish performance on unseen coaches' film.

### Timing from the desktop player

Both builds ran on battery in Low Power Mode on an 18 GB M3 Pro. Each test used the packaged player and service on loopback, isolated libraries, one attempt and source hash checks. Three complete batches ran locally. The first two iterations took 482.2 and 463.9 seconds in background jobs. The final batch started from scratch after the pass attribution check changed. The final 11 jobs took 489.7 seconds versus 642.7 previously. The three highlights took 434.9 versus 561.0 seconds. These are sequential runs on a shared desktop, without control for load or disk caching.

All times below are seconds. Film, first 3D and split view start at file selection in the running player. Median first picture was 0.169 seconds. Job time covers background processing only. A dash indicates no 3D replay.

| Input | Film | First 3D | Split view | Previous job | Final job | 3D / shots | Analysis |
|---|---:|---:|---:|---:|---:|---:|---:|
| Northwestern / Michigan | 0.164 | 27.34 | 197.01 | 197.46 | 189.58 | 13 / 16 | 3 |
| Oregon / WSU | 0.250 | 48.56 | 137.41 | 202.08 | 134.72 | 8 / 10 | 4 |
| SF / Seattle | 0.200 | 32.03 | 113.43 | 161.47 | 110.56 | 5 / 7 | 2 |
| SF / Seattle excerpt | 0.313 | 13.81 | 14.05 | 19.75 | 13.36 | 1 / 1 | 1 |
| Oregon / WSU excerpt | 0.179 | 8.55 | 8.71 | 12.31 | 8.36 | 1 / 1 | 1 |
| UCF kickoff | 0.148 | — | — | 9.52 | 6.34 | 0 / 1 | 0 |
| Baker kickoff | 0.132 | — | — | 14.62 | 9.51 | 0 / 1 | 0 |
| Devin, low stadium | 0.169 | — | — | 12.50 | 8.31 | 0 / 1 | 0 |
| Milton, low stadium | 0.148 | — | — | 12.27 | 8.55 | 0 / 1 | 0 |
| Burros, obstructed | 0.207 | — | — | 0.43 | 0.22 | 0 / 0 | 0 |
| Ravens / Packers, low frame rate | 0.114 | — | — | 0.27 | 0.18 | 0 / 0 | 0 |

| Highlight stage | Previous seconds | Final seconds |
|---|---:|---:|
| Shot scan | 69.00 | 38.00 |
| Player detection | 165.11 | 124.61 |
| Calibration | 91.40 | 78.84 |
| Formation and role checks | 35.80 | 43.49 |
| Player identities | 58.67 | 49.61 |
| Jersey recognition | 54.09 | 47.13 |

The scanner now prefetches bounded groups of thumbnails in source order. Sparse cache discovery defers color conversion on frames that will be discarded. Ball candidates use the playing area with a margin for context. Stages can overlap. The stage table measures the full build, so one optimization cannot be credited with the total difference.

To audit a new local benchmark, run `python -m scripts.audit_replay_evidence PATH_TO_BENCHMARK --reference docs/calibration/film-set-results.json`. The audit reads source hashes, recorded jobs, camera maps and raw tracking evidence. Film-only shots and recordings without a candidate remain in the output.

## Zoom and end-zone check · December 14, 2026

The [combined desktop build](calibration/film-set-zoom-results.json) opened all 11 files from scratch on an M3 Pro Mac with 18 GB of memory. First picture took 0.145–0.385 seconds (median 0.227). Five uploads reached verified split view. Four provided image tracks only and two had no playable field shot. These are development files. The two labeled excerpts come from the same games as two of the highlights.

### Coverage on the same frames

| Fixed sample across three broadcasts | Prior build | Combined build |
|---|---:|---:|
| Original 23 windows · 297.009 s | 168.895 s (56.9%) | 183.143 s (61.7%) |
| Later 35 windows · 372.178 s | 210.377 s (56.5%) | 267.816 s (72.0%) |

All 210.377 previously mapped seconds in the 35 windows remained mapped. A saved projection means that the app can place a point on a field. The percentage does not measure whether the position is correct, how many players were found or how much of a full game the scanner missed.

The app produced 3D for 21 of 33 current highlight candidates, compared with 18 of 35 previously. Five qualified for analysis. All five were free of camera warnings. The prior run had seven eligible and four without warnings.

### Timings in the actual app

All columns through split view are seconds. Job time comes from the local backend. First picture, first available play and verified split view are timed from file selection. For a single replay, first 3D uses the replay-ready event. The player checks split view after the job. The runner verifies each shot of each split-view recording and checks that each analysis started once in an empty library.

| Recording | Picture | First 3D | Job | Split view | Candidates | 3D | Analysis ready |
|---|---:|---:|---:|---:|---:|---:|---:|
| Northwestern / Michigan highlights | 0.203 | 37.177 | 197.460 | 202.563 | 16 | 8 | 1 |
| SF / Seattle highlights | 0.294 | 48.211 | 161.468 | 163.498 | 7 | 5 | 2 |
| Oregon / Washington State highlights | 0.227 | 73.511 | 202.084 | 203.980 | 10 | 8 | 2 |
| SF / Seattle excerpt | 0.385 | 20.196 | 19.751 | 20.498 | 1 | 1 | 1 |
| Oregon / Washington State excerpt | 0.228 | 12.546 | 12.313 | 12.796 | 1 | 1 | 1 |
| Baker kickoff | 0.162 | — | 14.619 | — | 1 | 0 | 0 |
| UCF kickoff | 0.178 | — | 9.517 | — | 1 | 0 | 0 |
| Burros, obstructed | 0.244 | — | 0.434 | — | 0 | 0 | 0 |
| Ravens / Packers, low frame rate | 0.145 | — | 0.272 | — | 0 | 0 | 0 |
| Devin, low stadium | 0.229 | — | 12.500 | — | 1 | 0 | 0 |
| Milton, low stadium | 0.196 | — | 12.268 | — | 1 | 0 | 0 |

The prior full run used AC power. The new run used battery in Low Power Mode. The 11 backend jobs totaled 642.7 seconds versus 545.2 seconds previously. The three longer jobs took 561.0 seconds versus 473.7. Calibration saved 31.7 seconds. Shot scanning, identity work and jersey recognition together took 70.9 seconds longer. The host power settings and the additional calibrated plays complicate the comparison. Detector time, field calibration and other stage timers may overlap.

| Highlights stage | Prior AC (s) | Current battery (s) |
|---|---:|---:|
| Shot scan | 44.65 | 69.00 |
| Person detection | 163.99 | 165.11 |
| Field calibration | 123.09 | 91.40 |
| Formation checks | 27.96 | 35.80 |
| Player identities | 34.14 | 58.67 |
| Jersey recognition | 32.10 | 54.09 |

The older signed build also ran three fresh uploads on battery in Low Power Mode, recorded in `batteryControl`. These are single runs on a shared Mac. Load and warm-up differed, especially for the first SF excerpt. They cannot isolate the effect of detector precision.

| Same battery mode | Prior detection (s) | Current detection (s) | Prior job (s) | Current job (s) |
|---|---:|---:|---:|---:|
| SF / Seattle excerpt | 17.665 | 6.737 | 54.605 | 19.751 |
| Oregon / Washington State excerpt | 10.388 | 4.900 | 18.369 | 12.313 |
| SF / Seattle highlights | 63.253 | 43.690 | 195.310 | 161.468 |

### What the cameras got right and wrong

The Oregon broadcast accounts for 56.27 of the 57.44 added seconds in the 35-window comparison. Northwestern gained 0.90 seconds and SF gained 0.27. All three added replays came from Oregon. The scanner rejected two prior film-only segments, a Northwestern announcement by an official and an Oregon close-up between plays. Both stay in the fixed comparison. The current 33 shots are the scanner's selections, with no independent inventory of missed plays.

The app issued field warnings on two highlight replays, down from six. In 230 sparse paint checks, 150 passed, three were weak and 77 lacked enough evidence to score. A warning-free replay can still have a field offset. Apparent agreement on the five-yard lines alone does not establish the location of the sideline.

- Northwestern shot 8 placed the far goal pylon 2.65 and 2.72 yards from its marked location on two late frames, down from 7.55 and 7.63 yards. The nearby 10-yard intersection stayed about 2.8 yards off.
- In Oregon shot 3, the earlier app mapped only the first of three selected pylon frames. The new app mapped all three. Downfield errors on those marks were under 0.1 yards, while the sideways errors were 3.08–3.27 yards.
- Oregon shot 5 had no prior field replay. The first zoom fix put the back pylon about 7.2 yards away. Checking the perspective change between frames reduced that to 1.79 and 1.86 yards on frames 7725 and 7772.
- The SF far pylon error grew from 0.95 to 2.10 yards during the sampled pan. It was 1.27 to 2.25 yards previously.

### Regression checks and player marks

The benchmark returned a regression status despite completing all 11 uploads. It flags the two removed film-only segments and a real loss of two analysis-ready shots in Northwestern. The previous shots 13 and 17 are now 12 and 16. The first has a field warning and the second has too few observed players from one team for spatial analysis. Neither has an observed ball. Oregon shot 8 lost eligibility because of uncertainty about the carrier. The prior Oregon shot 10, now 9, gained eligibility. The per-recording count hides that exchange. The report tracks changes by exact source-frame interval in `analysisChangesOnIdenticalWindows`.

Across the 16 marked frames in the two short clips, 260 of 268 visible players matched, up from 259, and 95 of 96 checked links kept their identity. One Oregon identity switch remains. The 14 SF passer and receiver checks on the short excerpt were all within a yard, with a maximum error of 0.934 yards. The same play in the longer cut had 12 of 14 within one yard and two missing. The earlier long run had one missing and one error above a yard. Missing positions stay in the denominator.

The camera-only build had a 2.62-yard error in the short clip. The combined build also includes the local identity, shot-filter and analysis-eligibility changes. The 11-upload results above come from that combined app, which has the same build hashes as the phase 1–3 app. The benchmark took 12 minutes 56 seconds wall time including launches and player checks. It ran the detector from scratch on all 39 selected shots. The local review in `runs/combined-camera/review.html` links 35 desktop captures, five before-and-after film comparisons and the job evidence. For storage, the completed benchmark libraries use byte-checked, copy-on-write media clones. The source files were unchanged.

## How the zoom and end-zone build works

The desktop app still requests the same local YOLO11s weights, a 1280-pixel input and 10 detector samples per second. On Apple GPUs the service runs that network in half precision. Changing precision can move a box or move its score across a threshold. The detector cache key changed along with the model settings. CPU and other model names retain their precision.

Background calibration tests for a plausible sideline and number row before asking native OCR to read individual digits. It caps the initial search and skips geometry it has already rejected. The deeper search remains available through Analyze. If no field anchor is verified, the camera worker stops and the detector finishes the image tracks. A coach can still review those on film.

The field solver also checks oblique views and the boundary between turf and a painted end zone. A repeated single yard number needs independent support from the end of the hash rows and the goal line. The solver checks which side of the grid can contain that line. Large or ambiguous corrections are rejected.

When perspective tracking loses the field during a zoom, the camera solver tries a simpler motion estimate using forward and backward optical flow on separated patches of turf or broad end-zone paint. It excludes players and the score strip. The corner search skips inactive image rows. A strong local fit in one corner can stretch the far end of the field. If the perspective denominator varies by more than 5% of its center value across a single step, the solver requires a new motion estimate with consistent scale, rotation and translation. Afterward, the solver checks the predicted lines against local contrast and corrects drift only when multiple stripes agree. Successive adjustments to one image reuse the same paint mask.

### Checking field positions

[Marked film points](calibration/film-set-field-marks.json) identify five fixed landmarks in four selected shots across all three longer files. Each measurement uses the saved inverse projection at the original source frame and compares the projected point with the field landmark in yards. The marks were estimated visually from 768 × 432 film views and scaled to the original image. The app never reads them. These are development checks, with two or three frames per landmark, subject to pixel placement error. A missing projection stays missing.

```sh
.venv/bin/python -m scripts.score_field_marks docs/calibration/film-set-field-marks.json runs/combined-camera/upload
```

### Comparing detector precision locally

From the repository root, run this check separately from the app uploads and tests. It uses the packaged weights and 16 identical source frames per recording in both modes. Four frames warm the predictor before each timed pass. The first mode alternates across recordings. The script checks the active precision and records power state for each pair. The [paired run](calibration/film-set-detector-results.json) on battery in Low Power Mode took 10.283 seconds at FP32 and 8.364 seconds at FP16 for 176 frames. That is 58.4 versus 47.5 ms per frame. Nine of eleven recordings took less time at FP16. These measurements include person detection and returning the boxes to the CPU. They exclude decoding, model warm-up, calibration and tracking.

```sh
PYTHONPATH=packages/tracking .venv/bin/python -m scripts.benchmark_detector_precision \
  "runs/combined-camera/Hindsight Desktop.app" --output runs/detector-precision.json
```

## Previous field calibration and shot detection run · December 13, 2026

On the same M3 Pro Mac with 18 GB of memory, the [new desktop run](calibration/film-set-field-results.json) opened all 11 recordings in 0.115–0.297 s (median 0.166 s). Five reached verified split view, four completed with people tracked on film only, and two produced no field candidate. Neither low stadium angle timed out. The [earlier build](calibration/film-set-results.json) timed out on both. The two kickoffs now have image tracks. All 11 are development recordings.

Times are seconds. The player measures picture, first available 3D play and verified split view from the upload action. The job clock measures the backend separately. For a single replay the player logs replay readiness directly. The automated player waits for the full job before checking every shot in split view. A dash means the player never reached that state.

| Recording | Picture | First 3D | Job | Split view | Candidates | 3D | Analysis ready |
|---|---:|---:|---:|---:|---:|---:|---:|
| Northwestern / Michigan highlights | 0.115 | 26.231 | 181.440 | 185.599 | 17 | 8 | 3 |
| Oregon / Washington State highlights | 0.166 | 51.480 | 174.734 | 175.774 | 11 | 5 | 2 |
| SF / Seattle highlights | 0.219 | 31.880 | 117.574 | 118.949 | 7 | 5 | 2 |
| SF / Seattle excerpt | 0.297 | 14.862 | 14.643 | 15.084 | 1 | 1 | 1 |
| Oregon / Washington State excerpt | 0.197 | 9.497 | 9.238 | 9.685 | 1 | 1 | 1 |
| UCF kickoff | 0.149 | — | 10.201 | — | 1 | 0 | 0 |
| Baker kickoff | 0.131 | — | 13.489 | — | 1 | 0 | 0 |
| Devin, low stadium | 0.167 | — | 11.339 | — | 1 | 0 | 0 |
| Milton, low stadium | 0.147 | — | 12.067 | — | 1 | 0 | 0 |
| Burros, obstructed | 0.186 | — | 0.266 | — | 0 | 0 | 0 |
| Ravens / Packers, low frame rate | 0.115 | — | 0.213 | — | 0 | 0 | 0 |

### What changed on the same film

Across the three complete highlights files, **18 of 35 candidates had 3D** (previously 6 of 23). Seven cleared the app's analysis checks (previously two). All six earlier field replays kept their original tracking results. The new replay windows span nine of the original windows completely and intersect five more. Nine have no 3D overlap. A window can contain frames where the camera could not be solved.

To compare the same source frames, count only frames with a saved camera projection inside the **original** 23 windows. This gives 168.895 s out of 297.009 s (56.9%), up from 95.211 s (32.1%). All previously mapped frames were retained. Another 41.481 s of projections fall outside those original windows. A projection means the app can put a position on a field. Verifying the right yard line requires independent landmarks.

| Highlights | Original film sampled (s) | Earlier projection (s) | Current projection inside sample (s) | New projection outside sample (s) |
|---|---:|---:|---:|---:|
| Northwestern / Michigan | 154.467 | 0 | 56.500 | 26.667 |
| Oregon / Washington State | 51.451 | 13.630 | 30.814 | 14.815 |
| SF / Seattle | 91.091 | 81.581 | 81.581 | 0 |

The combined scan time fell from 56.789 to 44.645 s. The three jobs together took **473.748 s, up from 302.964 s**. The scanner selected 372.178 s of footage, up from 297.009 s. Detection (164.0 s) and calibration (123.1 s) took the most time, followed by identity (34.1 s), jersey checks (32.1 s) and formation (28.0 s). Oregon and SF also took longer to offer their first replay. These are single sequential runs.

### Where the result is still weak

Of 197 sampled frames across the 18 long-form replays, 128 passed the automatic paint check, eight fell below threshold and 61 had too little visible paint to score. The check can miss a shift to the adjacent stripe. Northwestern shot 8 visibly drifts late in the play, with five weak samples starting at frame 2646. Shot 13 has two weak samples. Oregon shots 1, 3, 7 and 8 have camera solutions on only 68%, 58%, 79% and 59% of frames respectively. The underlying film remains available during gaps.

The app checks whether a play can be submitted for analysis separately from camera warnings. Three of the seven eligible shots have a warning (Northwestern 13, Oregon 3 and 8). Only **four** were eligible without a warning (Northwestern 4 and 17, SF 4 and 5). Even these need an independent check of field position.

Sampling three frames from each of the 17 film-only candidates exposed two clear scanner errors. Northwestern 11 shows an official making an announcement. Oregon 9 follows a single player between plays. Other candidates include real action viewed from behind the offense, at the goal line or too close to see both hash rows. Oregon 2 and 10 show wider field views that also failed calibration. All of these stay in the denominator.

The two short labeled clips still matched 259 of 268 visible athletes and 95 of 96 same-person links on 16 marked frames. The three longer files lack an independent play inventory and labeled player paths. Shot recall, field error in yards and identity through tackles remain unmeasured on them.

## What changed in the desktop pipeline

The scanner measures the visible field between the crowd and foreground obstructions. It looks for sustained wide views and for dissolves between cameras. It uses the motion already measured during the scan to bound a long shot, avoiding a second round of video seeks. For continuous views lasting at least a minute it looks for quiet intervals between bursts of field action. Only the synthetic tests exercise that last path. The upload worker still limits each accepted window to 20 seconds.

When the original paint solver fails, the new local [grid solver](../packages/tracking/gridiron_tracking/registration/stripe_grid.py) looks for faint five-yard stripes and regularly spaced one-yard ticks on both hash rows. It compares projected yard numbers against OCR from separate frames. If it can read only one stripe, it also needs a visible goal line with hashes ending there. It checks the resulting field against perspective, turf and paint. Ambiguous fits stay on film.

Desktop uploads use bounded geometry and OCR for both single shots and longer recordings. Explicit reanalysis can still request the deeper local model search. The formation stage can also use a local model for an ambiguous roster. No detector or player model was trained in this comparison.

## Earlier build · December 13, 2026

The [local manifest](calibration/film-set.json) covers 11 development recordings in eight groups on an M3 Pro Mac with 18 GB of memory. It includes excerpts and their longer source broadcasts. Both UCF recordings share one conservative group because their independence is unconfirmed. **No game in this set qualifies as an unseen test.** The [report](calibration/film-set-results.json) includes input and build hashes, shot outcomes, timings and the separate empty holdout group.

All 11 showed a first frame in 0.115–0.484 seconds. Four reached verified split view. One completed with image tracks only. The scanner rejected four recordings, including two kickoffs. Both low stadium angles reached the 120-second deadline during field calibration. An earlier Milton attempt ran out of disk space before job creation. The report preserves that infrastructure failure separately and counts the fresh retry once.

| Complete highlights upload | Duration | First picture | First 3D available | Background job | 3D / candidates | Analysis ready |
|---|---:|---:|---:|---:|---:|---:|
| SF / Seattle | 180 s | 0.213 s | 29.197 s | 99.152 s | 5 / 7 | 2 |
| Oregon / Washington State | 273 s | 0.363 s | 45.847 s | 61.471 s | 1 / 5 | 0 |
| Northwestern / Michigan | 240 s | 0.484 s | None | 142.3 s | 0 / 11 | 0 |

Across these three broadcasts the scanner proposed 23 windows. Six produced field replays and 17 produced image tracks only. The app opened and checked all candidates on the first two broadcasts. On the third, field calibration failed throughout. The job wrote 11 film tracking files. The player stopped its automated check without entering split view. The sole Oregon replay solved camera motion on 68% of its frames.

Candidate counts exclude any plays missed by the scanner. They may include close-ups. These three files are highlights. Measuring full-game recall requires a separate play inventory prepared before inspecting the scanner.

Only the short SF and Oregon excerpts have player marks. At 16 sampled frames, the direct box checks matched 259 of 268 visible athletes. Three boxes went unmatched. Of 96 same-person links, 95 held and one changed in Oregon. These pooled counts describe these excerpts. The report also gives each labeled game equal weight. Neither measure establishes continuous identity through contact, field error in yards, or accuracy on the longer broadcasts.

## Run a comparison

From the repository root, with the local footage and packaged Mac app present, choose a new output directory on a volume with space for uploads, working files and swap.

```sh
.venv/bin/python -m scripts.benchmark_film_set \
  "runs/combined-camera/Hindsight Desktop.app" runs/film-set-check \
  --manifest docs/calibration/film-set.json \
  --baseline docs/calibration/film-set-zoom-results.json

.venv/bin/python -m scripts.compare_film_windows \
  docs/calibration/film-set-zoom-results.json runs/film-set-check/report.json
```

Include the matching camera folders to reproduce both the original 23-window and later 35-window comparisons. Without them the comparison measures only window overlap. The projection check reads each saved preview plan and counts nonempty maps by source frame.

```sh
.venv/bin/python -m scripts.compare_film_windows \
  docs/calibration/film-set-results.json docs/calibration/film-set-zoom-results.json \
  --camera-folders runs/crossfilm/trial runs/combined-camera/upload

.venv/bin/python -m scripts.compare_film_windows \
  docs/calibration/film-set-field-results.json docs/calibration/film-set-zoom-results.json \
  --camera-folders runs/fieldfix/upload runs/combined-camera/upload
```

- Paths in the manifest are relative to the repository root. The original video bytes must match the pinned SHA-256. The runner checks label provenance, rejects duplicate files and forbids putting a game in both splits. It cannot detect a mislabeled re-encode or an unreported use of a holdout.
- The runner uses the production player and backend on loopback, disables online model lookups and runs one film at a time. The clock for picture and playback starts at selection. Job time comes from the backend. The per-recording deadline starts at player launch, after backend startup. A deadline is a censored observation. Never substitute it for a completion time.
- Read `recordings.json` for incremental results and `report.json` for both splits. No candidates, timeouts, film-only tracking, 3D output, verified playback and analysis eligibility stay distinct. Each verified recording requires a split-view event and a matching player event and capture for each candidate.
- Missing labeled frames and missing links count as misses. IDs are local to a shot. The evaluator uses the existing [one-to-one point audit](../scripts/audit_tracking_visibility.py) on exact source frames. Image-only tracks have no 3D roster credit. Unlabeled films contribute operational outcomes only.
- A baseline comparison requires identical recordings, groups, views, splits, deadlines and labels. It flags per-recording losses in playback, tracked shots, replay counts, analysis eligibility and sampled player results. Changes in candidate counts merit review against the film. The command returns nonzero for regressions, invalid runs, incomplete jobs, timeouts or unverified replays. Inspect the report even on failure.
- The window comparison measures the exact intersection of the two runs in source frames. It counts partial overlaps only for the time they cover, carries missed windows forward, and lists replay time outside the original candidates separately. It makes no assumptions about a fixed shot count.

## Before claiming improvement

1. Check field alignment through fast pans, weak stripes, zooms and changes of camera. Profile formation checks on crowded lines of scrimmage. A replay window can contain frames with weak field alignment or too little visible paint to score.
2. Reserve new complete games before adjusting the pipeline. Group every angle, cut, transcode and excerpt from the same game together. Keep games used for training, parameter selection or diagnosis in development. Freeze the build, manifest and labels before evaluation. Omit `--baseline` on the first run of a new set.
3. Mark play boundaries, field landmarks and visible athletes on original frames. Include crossings, cuts, contact, occlusion and re-entry. Review identity switches and missing links separately. Preserve uncertain marks. Score known playable shots missed by the scanner against the independent inventory.
4. Report by game and camera type, including the weakest group. Once a holdout influences a fix, move its entire game into development and reserve fresh footage for the next acceptance test.
