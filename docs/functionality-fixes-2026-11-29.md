# Upload reliability and tracking correctness — November 29

This batch addresses the first two priorities from the project audit: reliable
upload/replay operation, then safer identity recovery and model output. It does
not complete installer packaging or establish accuracy on arbitrary footage.

## Upload and replay

- Native multipart upload uses a temporary file and `UploadHandlerFile`, with a
  64 KB copy buffer. The video and multipart body are no longer duplicated in
  managed memory. Temporary disk space is required for one extra video-sized file.
- Decoded footage uses an exact-pixel LRU capped at 256 MiB by default. A streaming
  decode pass establishes the readable prefix, including truncated videos; it
  does not retain the whole clip. `FOOTBALL_FRAME_CACHE_MB` changes this budget.
  Model memory and operating-system decoder allocations are separate.
- SQLite persists job payloads, progress and results. An OS lock admits one
  inference worker across API processes. Interrupted running work resumes under
  the same ticket and reuses valid stage caches. Retry and cancellation are
  available; cancellation takes effect at an analysis checkpoint.
- The native app saves its ticket per backend URL and resumes polling after
  reopening. The browser retains `?job=` and tolerates temporary disconnections.
- Unity source changes publish their index, suggestions, cache and first play
  together. Superseded responses cannot replace a newer selection. Rapid
  navigation advances from the requested selection while the displayed selection
  changes only after success. Failed suggestions can be retried.
- Browser video replays synchronize original footage with the replay controls.
  Clips without usable field coordinates remain available as source footage.
  Explicitly failed calibration cannot be exported as trustworthy yard positions.

## Tracking and model output

Single-player reverse recovery now requires a unique earlier identity match and
rejects implausible field-position jumps. A torso-only mask is not a foot
observation: when its height falls below 65% of both endpoint body heights, that
sample remains estimated while the rest of a valid reverse trace can recover.
Another player's assigned body is never overwritten. These are conservative
checks, not proof of identity under every occlusion or camera change.

Ball speeds are derived from adjacent positions and timestamps through the shared
exporter. Seven saved receiver simulations were refreshed without changing their
positions, frame IDs or timing. The simulated portion carries model provenance.

Receiver win-probability conversion now excludes the same held-out games as the
receiver model. The original refit caches are absent, so the 67 legacy records
have their unvalidated win-probability estimates withheld. Their completion and
expected-points estimates are unchanged. New independently evaluated estimates
still require regenerating the scoring data. A served simulation uses its own
embedded verdict, preventing a stale in-memory record from naming another target.

## Real acceptance checks

The combined Python/API suite passed **615 tests in 62.19 seconds**. After the
two saved examples were refreshed, **67 replay/API checks passed** again. The Mac
build runs real Unity Awaitable ordering, multipart-memory and
timeline/provenance checks rather than source-text assertions.

| Check | Result | Limits |
| --- | --- | --- |
| Actual API process death | Ticket `d17d1e160510` resumed as attempt 2 and completed; result survived another restart | Existing detector, calibration and SAM caches reused |
| Native file-backed upload | Ticket `78d74786bac5` accepted Oregon footage; quitting/reopening the app resumed it and automatically opened the replay | Same source content; render stage 150.3 seconds, not a cold-run benchmark |
| Oregon replay | 19 IDs on all 62 frames; teams 8/11; 837 observed and 341 estimated samples; 5/6 reverse repairs accepted, 16 missing samples recovered and one corrected | No visible ball flight; pass review remains unavailable; footage appears to show a running play |
| SF/SEA automatic passing clip | 22 IDs on all 97 frames; teams 11/11; 11/13 reverse repairs accepted, 36 missing samples recovered and 10 corrected | Detector/calibration/SAM caches reused; no new manual annotations |
| Defender behind the QB | `p16` recovered eight missing samples and corrected eight drifted samples; four torso-only samples left estimated; recovered internal throw sample 1.37 yards from QB | This is one inspected recovery, not dataset-wide identity accuracy |
| Passing-clip model endpoint | HTTP 200; 69 forecast frames; throw/arrival inferred from seven actual image sightings | Low confidence, incomplete observed roster and unknown completion; model estimates are labeled |
| Browser | Source seek/play synchronization, source-only failure handling, saved-ticket result opening and receiver/video comparisons exercised | Checked locally at narrow and desktop widths |
| Mac standalone | Real Unity build and loader/multipart/timeline verification passed | Windows runtime and portable installation remain unverified |

Both replay consistency audits reported no roster/team changes, capacity violations,
nonfinite coordinates or steps beyond the configured display limit. Estimated
positions remain explicitly labeled and are not counted as detections.
The SF/SEA and Oregon example track/play files are refreshed from these runs
through the same shared exporter; the Northwestern example remains its earlier run.

Local evidence is under `runs/demo/`: `functional-final-tests.log`,
`unity-build.log`, `durable-live-restart.log`, `native-streamed-job.json`,
`native-streamed-audit.json`, `functional-sf-sea-final-audit.json`,
`functional-video-review.json`, `native-resume-complete.jpg` and
`video-review-complete.png`. Logs, source videos, models and binaries are ignored.

## Performance experiments

On the same 12-frame SF/SEA sequence, FP32 object batch 1 took 114.4 seconds;
FP32 batch 2 took 107.8 seconds with identical boxes. FP16 batch 2 took 37.8 seconds
but shifted one foot by 20 pixels and reached a minimum box IoU of 0.155. Therefore
FP32 batch 1 remains the MPS default. `scripts/benchmark_sam.py` reproduces the
comparison; precision/batch overrides are experimental. These short-sequence
measurements do not establish full-clip throughput or accuracy.

## Follow-up external review

CodeRabbit raised 6 issues: 2 major and 4 minor. All were verified against the
implementation and addressed in this batch.

| Severity | File | Impact and fix |
| --- | --- | --- |
| ⚠️ Major | `packages/tracking/gridiron_tracking/render.py` | Lazy decoding lost support for overstated container frame counts. Discover the readable prefix without retaining the clip; test truncated and empty prefixes. |
| ⚠️ Major | `packages/counterfactual/gridiron_counterfactual/receiver/api.py` | A replaced trajectory could inherit a stale target record. Validate the embedded verdict and never borrow an unverified separate choice; test replacement without store reload. |
| ℹ️ Minor | `apps/api/api/video.py` | A rejected pass review could still be saved. Check identity freshness before mutation; test unchanged file bytes on HTTP 409. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Editor/DemoBuild.cs` | Cancelling scene preparation did not stop the build. Propagate cancellation before verification/build while preserving batch behavior. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs` | Repeated Next requests selected the same pending play. Keep a requested cursor; controlled Unity Awaitables verify reordered rapid navigation. |
| ℹ️ Minor | `packages/tracking/gridiron_tracking/render.py` | Invalid cache-budget parsing could leak an opened video. Parse before opening and keep setup inside cleanup protection. |

The four CLI scopes completed against `f106982` on an isolated snapshot. Their
reported reviewed-file lists cover modified tracked source files; newly added
helpers/tests, generated examples and later fixes are not claimed as externally
re-reviewed. Functional tests and real acceptance checks are separate evidence.

## Remaining release work

Cold analysis speed and football detection on unseen passing clips remain open.
The conservative ball detector was not relaxed: lowering its size threshold did
not add accepted sightings on the known pass. More supported passing clips and
negative controls are needed before changing it. No run invented ball evidence
to enable a review.

The original audit's general receiver-export staging, sparse evaluation JSON,
tackle-report and out-of-range-target issues remain planned. Win-probability
refitting remains pending with legacy values safely withheld. Backend/model
packaging, Windows native upload, clean-machine installation, onboarding, stadium
integration and animation polish remain later release gates.
