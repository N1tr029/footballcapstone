# Hindsight project audit — November 29, 2026

Scope: automatic football video upload, tracking and individual backward recovery,
replay, model review, desktop application and presentation quality. The product is
a video-review application. Stadiums and animation improve its presentation; player
controls and playable football are outside this scope.

**Release assessment: integrated local demo; not ready for general distribution.**
The reviewed changes connect the Unity frontend and receiver models to the video
API, browser review desk, native upload workflow and local launcher.
Passing tests and a successful Unity build do not establish tracking accuracy on
arbitrary footage or a working installation on a clean Mac/Windows machine.

**Functionality follow-up:** the [upload/recovery fixes](functionality-fixes-2026-11-29.md)
address all seven major issues from this original review. Jobs now persist across
restarts, native upload and decoded-frame memory are bounded, source switching
is guarded, and recovery/model-output checks are stricter. The follow-up passed
615 Python/API tests, a real Mac build, actual backend-crash recovery, native
app-close/reopen upload recovery and a live passing-clip model review. The initial
measurements below remain historical; the linked report has the current evidence
and remaining release gates.

**Desktop follow-up:** the [application readiness report](application-readiness-2026-11-29.md)
records the later 634-test suite, integrated CC0 stadium/UI, automatic Michigan team/identity
repair, Mac/Windows builds and bundled local-service checks. It supersedes the historical
Windows/stadium preparation rows below. Downloadable preview archives are built locally;
publisher signing, a Windows GUI launch and clean-computer model setup remain open.

## Verified evidence

| Area | Evidence | Assessment |
| --- | --- | --- |
| Python/API regression suite | `593 passed in 62.96s`; `runs/demo/pytest-audit.log` | Pass |
| Mac standalone build | Unity 6000.6.3f1; `Build Finished, Result: Success`; `runs/demo/unity-build.log` | Pass |
| Unity JSON/timeline checks | `DemoVerify.Run` executes during the real build, including legacy JSON, three dense automatic examples, observed/estimated state and receiver review metadata | Pass |
| Recorded replay | Standalone app loads 115 recorded plays, navigates plays and changes camera; result cells retain play type/yards/TD metadata | Pass on this Mac |
| Saved automatic video replay | Oregon example renders with 19 retained identities, changing observed counts and estimated-position labels | Pass for the fixture; not a new accuracy measurement |
| Receiver alternative | Real/Suggested switches to a saved alternative; explicit simulation banner and model-estimate summary render | Pass for seven precomputed pairs |
| Browser review desk | Recorded/video/receiver libraries, playback and synchronized original/model field views exercised | Pass locally |
| Native upload | macOS chooser accepts Oregon MP4; real `POST /video/uploads` returns a job, reuses identical source content and starts automatic analysis | Pass for this clip; limits below |
| Windows application | Official build-support package downloaded; no Windows executable, picker or Windows runtime verification | Not verified |
| New stadium/turf | Generic CC0 assets downloaded to `Assets/Art/Environment`; not installed into the scene or included in the verified app | Preparation only |

Implementation fixes are committed as `1843b15` on `codex/end-to-end-demo`.
Raw logs, binaries, model weights and source videos are local ignored artifacts. The
external code review used an isolated source snapshot. The draft integration PR is [#11](https://github.com/N1tr029/footballcapstone/pull/11),
stacked on the tracking branch; it is not merged to main.

## Fresh upload acceptance

The native app chose `data/runs/upload-validation/oregon.mp4`, with no player,
field, identity or pass annotations. The service reused source `e9d3f4ac14e2`
and created analysis job `45ed81609f82`. Valid detector/calibration/role caches
were reused; SAM completed its forward and individual recovery work.

**Completed successfully.** The native app opened the replay automatically;
the browser also resumed the job URL and opened the result. The backend finished
in **988.18 seconds (16 minutes 28 seconds)**. Detector and registration caches
were reused; SAM tracking and rendering were computed. This is not a cold-run
throughput benchmark and performance remains a release concern.

The result has **19 IDs on all 62 replay frames** (8 teamA, 11 teamB), 841
observed and 337 estimated player samples. Six of six individual backward checks
were accepted, restoring 20 missing source samples and correcting one drifted
sample. The consistency audit found no roster changes, team changes, capacity
violations, nonfinite coordinates or display steps beyond its configured limit;
the largest display step is 1.204 yards at 10 Hz. These checks do not independently
establish every player's physical identity or positional accuracy.

The football has 15 carrier-estimated poses and **zero accepted flight sightings**.
The output correctly remains `analysisReady:false`, and both clients explain that
model review is unavailable. Automatic tracking/replay passed for this clip;
automatic pass review did not become available. No manual annotations were supplied.
The run found no jersey numbers.

Evidence: `runs/demo/native-upload-job.json`, `native-upload.play.json`,
`native-upload-audit.json`, `native-upload-complete.jpg` and
`upload-review-complete.jpg`. The current MPS budget completed this run without an
observed inference failure; one successful clip is not a universal memory guarantee.
An earlier attempt was interrupted by a whole-machine restart. Its job ticket
could not be recovered after the API restarted.

Previously completed [automatic upload validation](video-upload-validation.md)
retains 21 identities across 65 Northwestern frames and 19 across 62 Oregon
frames, with repeated individual backward repairs. Both lack accepted ball flight
and correctly remain unavailable for pass review. Two low-angle clips lack
accepted field calibration; an obstructed clip has no usable field shot. These
are known input limitations, not evidence that every upload works.

## Work in priority order

### P0 — prove and preserve the automatic analysis result

1. **Retain the fresh native upload acceptance check (passed).** Check output JSON against the
   shared Hindsight schema; verify finite coordinates, constant retained IDs,
   immutable team assignment, at most 11 per team, source timestamps and explicit
   observed/estimated states. Inspect individual recovery results and crossing
   intervals against the source footage. Stable membership alone cannot prove a
   player was kept at the correct location.
2. **Bound upload/inference memory and measure completion time.** The native
   uploader currently buffers the whole video and its multipart body in RAM.
   Replace this with file-backed/streamed multipart upload preserving `file` and
   `autoAnalyze`, and test large-file memory use before claiming full-game support.
   The current inference fixes limit the MPS allocator to half the recommended budget and clear unused SAM cache.
   Six regression cases verify configuration; only a completed real inference run
   can establish whether this Mac stays within budget. Measure cold and cached
   runs separately. Do not run a Unity editor build alongside inference.
3. **Make jobs durable and recoverable.** Persist job state, source association,
   stages and output references. On restart, mark interrupted work and offer a
   safe resume/retry using valid caches. Currently job tickets live in process
   memory; restarting the API makes them disappear. Keep the existing protection
   against duplicate uploads and simultaneous duplicate analysis.
4. **Protect replay correctness and provenance.** The native Film
   library currently includes old low-angle outputs with collapsed geometry;
   the warning is visible, but the application still draws them on the field.
   Classify these as unavailable for yard-coordinate replay and show the source
   clip plus a concise explanation. Never substitute pixel positions for yards.
   Also isolate asynchronous source switches, initialization and caches by their
   owning request/generation. Delayed old requests must not restore an earlier
   source, populate a newer source's suggestions or cache the wrong alternative.
   Fix estimated-player label state when reusing actors across clips.

Acceptance: supported upload finishes without operator annotations, its result
opens in both clients, and restart/retry does not strand the upload or duplicate
expensive jobs. Unsupported footage reaches an explicit recoverable result.

### P1 — make the whole review workflow usable

5. **Expand the accuracy benchmark.** Add elevated NFL/college views, pans,
    crowded blocking, repeated occlusions, cuts and unsupported camera angles.
    Measure identity switches, false team changes, missed visible players,
    positional error, gap length, backward-repair correctness and ball-flight
    recall. Retain automated invariants, but also compare selected frames to
    independent reference labels. Reference labels used for evaluation must not
    become required annotations in the upload pipeline.
6. **Improve the football evidence.** Current college examples mainly have
    carrier estimates, not directly observed flight. Evaluate a football-specific
    detector and temporal candidate validation, then rerun throw/catch and review
    readiness tests. Never create a pass merely to unlock the model. Jersey
    recognition remains optional and requires temporal agreement.
7. **Validate upload-specific review and alternatives in each client.** The
   browser already calls the video review API for eligible uploaded clips, but
   this audit has not yet exercised that path with a freshly uploaded,
   review-ready clip. The seven saved receiver pairs demonstrate a separate
   feature; they do not prove a newly uploaded video produces an alternative.
   Exercise the video review API with sufficient real evidence, surface its
   result in the current clip and verify the native workflow too. Keep unavailable
   reviews disabled with a clear reason. Evaluate model estimates on held-out
   plays; a large estimated gain on a saved example is not proof of forecast
   accuracy or that the original decision was wrong. The win-probability converter
   must exclude each held-out game too. Correct simulated ball speed in the
   generation source and regenerate all affected saved alternatives.
8. **Show source footage beside the reconstruction.** Current comparison views
   compare original/model field data. Add a source-video player synchronized by
   source time, with detected/estimated/recovered states inspectable. This makes
   the reported defender-behind-the-quarterback failure directly reviewable.
9. **Add onboarding and a job library.** Provide a clear first-launch screen,
   upload entry, supported-clip guidance, backend/model readiness, named uploads,
   queued/running/completed/partial/failed states, progress, retry and cancellation.
   Current duplicate-looking “Uploaded play 1” entries and long raw technical
   warnings are inadequate. Keep diagnostic detail expandable, and stack review
   cards on narrow screens rather than squeezing them into thin columns. Expose the current
   ten-shot analysis cap and selected/skipped counts; a full-game upload must not
   be presented as if every play was processed.
10. **Choose and implement the distribution runtime.** For the first desktop
   release, bundle/manage a local backend and its dependencies rather than
   requiring a repository, `.venv` and a terminal. Add model download/checksum,
   disk/memory preflight, health checks, graceful shutdown and offline example
   mode. Verify the Windows model runtime independently; this Mac's MLX setup
   is not proof of Windows support.
11. **Finish platform packaging.** Add the Windows native chooser and reproducible
   Windows build. Produce versioned Mac/Windows packages; handle signing and
   first-launch behavior. Test install → upload → analysis → replay → review on
   clean machines for both platforms. The current `.app` is a local development
   build and no Windows runtime claim is justified yet.
12. **Add a repeatable release gate.** Automate Python/API checks, Unity build/data
    checks and a small client smoke suite. Record exact commit/build/model
    versions, fixture provenance and performance results. A real video test is
    required in addition to unit tests. Stage receiver report/simulation exports
    before replacing served files so failed generation preserves the prior data.
    Guard interactive scene preparation with a save/cancel decision before it
    closes modified scenes; keep batch builds noninteractive.

Acceptance: a teammate can install, start and complete a supported review without
Unity Editor, developer tools or manually starting Python. A poor clip fails
clearly without displaying unsupported model claims.

### P2 — improve presentation

13. **Integrate the generic stadium and turf.** Keep the existing field's yard
    geometry, remove the generic model's soccer pitch/goals, establish scale,
    lighting, shadows and camera framing, and record asset provenance. The unused
    glTF importer dependency is deferred until the stadium integration so the
    current verified build does not depend on an untested package addition.
14. **Improve locomotion without moving the data.** Match stride/animation speed
    to replay velocity, improve turns and foot contact, and reduce skating. Keep
    root motion from overriding tracked positions; no gameplay movement physics
    are needed. Check play/pause, scrub, reverse and speed changes for pose pops.

Acceptance: better graphics preserve field coordinates and provenance; quality
improvements show measurable gains on unseen clips rather than only smoother
rendering of estimated positions.

## CodeRabbit review

The initial full-diff review was rejected with `payload_too_large`. The review
was split into API, tracking, receiver and Unity script scopes against
`carrier-ball`, excluding large generated/imported art from those source scopes.
All four scopes completed successfully. **CodeRabbit raised 20 issues: 7 major
and 13 minor. After the functionality follow-up, 14 are fixed, one is partially
remediated and five remain planned. All seven original major issues are addressed.**
These source scopes exclude imported/generated art, native picker code and root
build/launch scripts; those are not claimed as externally code-reviewed. Actual
build, picker and launch checks are separate evidence above. Functional
observations above are independent of CodeRabbit. The fixes were validated by
tests. A separate follow-up source review raised six further issues, all addressed;
its coverage and validation limits are recorded in the linked follow-up report.

Per scope: API raised 2 major issues; tracking raised 1 minor; receiver raised
8 minor; Unity scripts raised 5 major and 4 minor. The first three fixes passed
59 targeted tests and the final combined suite passed 593 tests. Locations below
refer to the original reviewed snapshot. Status below includes the follow-up;
saved estimates are not treated as validated model accuracy.

| Severity | Location | Impact | Concrete fix / validation |
| --- | --- | --- | --- |
| ⚠️ Major | `packages/replay-engine/hindsight/Assets/Scripts/UI/VideoUploadPanel.cs:74` | Whole-video buffering plus multipart serialization can exhaust RAM before a large upload is transmitted. | Fixed in the functionality follow-up: use streamed/file-backed multipart data, retain both upload fields and verify memory stays bounded as file size grows. P0 upload gate. |
| ⚠️ Major | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs:79` | A superseded source switch can roll back the active source after a newer switch succeeds. | Fixed in the functionality follow-up: give switches ownership tokens; roll back only the still-owning failed operation. Test reordered Video/ReceiverWhatIf responses. |
| ⚠️ Major | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs:132` | Stale suggestion initialization can mutate the new source's list and replace a play selected later. | Fixed in the functionality follow-up: fetch into local results, then verify ownership before mutating suggestions, raising events or loading the first play. Test delayed old initialization after a new user selection. |
| ⚠️ Major | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs:243` | A stale Backend request can insert its alternative into the ReceiverWhatIf cache under the same play ID. | Fixed in the functionality follow-up: check ownership before cache insertion and/or scope keys by source generation; test matching IDs with reordered responses. |
| ⚠️ Major | `packages/replay-engine/hindsight/Assets/Scripts/Editor/DemoBuild.cs:30` | Interactive Prepare Demo closes scenes before asking about unsaved edits. | Fixed in the functionality follow-up: ask Unity to save/cancel modified scenes before replacement and honor cancellation; retain noninteractive batch behavior. No unsaved-scene loss was observed during this audit. |
| ⚠️ Major | `apps/api/api/video.py:274` | Upload files enter the deduplication candidate namespace before writing/validation finishes. Concurrent requests can select an incomplete candidate. | Fixed: uploads are staged outside the namespace, then atomically published/deduplicated under the upload lock. A concurrent-request test verifies unpublished data is invisible and both requests resolve to one valid source; invalid uploads clean up their staged file. |
| ⚠️ Major | `apps/api/api/web/app.js:186` | Recorded-library startup failure prevents reading a saved `?job=` URL and resuming an otherwise valid analysis job. | Fixed: a job URL is resumed independently of recorded-library initialization. Startup tests cover job resume, job failure/button recovery and normal recorded startup. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/whatif.py:200` | The WP converter can train on outcomes from the supposedly held-out game. Completion/EPA cross-scoring alone does not exclude that leakage. | Partially remediated: matching held-out-game conversion is implemented and tested; unvalidated legacy WP values are withheld in API and clients. Independent scoring/refit regeneration remains pending. |
| ℹ️ Minor | `packages/counterfactual/reports/receiver_whatif_plays/2022090800_1208.json:1` | Moving simulated football positions report `s:0`, contradicting their displacement and time interval. | Fixed in the functionality follow-up: compute speed in the simulation source and regenerate affected outputs; check speed against displacement without altering existing positions/timing. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/export.py:129` | Export deletes served alternatives before replacement generation succeeds; a missing cache can remove usable data. | Stage all new records/plays, publish only after successful generation, then remove obsolete outputs. Inject a generation failure and verify prior served files remain readable. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/api.py:57` | Valid JSON lines containing `null` or arrays can abort loading all receiver records. | Fixed in the functionality follow-up: validate record objects/IDs before indexing and skip malformed entries; test malformed lines surrounding valid records. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/tackles.py:141` | Tackle reports use only credited plays as the denominator, inflating costly-miss shares. | Track all successfully processed plays separately and use that denominator; test two processed plays with credit on only one. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/tackles.py:132` | A scan with no contacts returns DataFrames without columns, breaking reports/CLI grouping. | Define empty-result schemas for misses and credits; test no-contact scans and zero-count reports. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/targets.py:175` | A throw-frame offset beyond available footage can index an empty table and abort processing. | Check requested-frame availability before accessing direction/features; test valid and out-of-range offsets. |
| ℹ️ Minor | `packages/counterfactual/gridiron_counterfactual/receiver/value.py:182` | Sparse calibration bins or constant predictions can serialize nonstandard `NaN` JSON values. | Skip empty bins, convert undefined measurements to null and serialize with `allow_nan=False`; test small and constant-result evaluations. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs:63` | Starting directly in ReceiverWhatIf mode leaves its toggle without a game source to return to. | Fixed in the functionality follow-up: choose Backend as the return source for Video/ReceiverWhatIf startup; preserve StreamingAssets offline startup. Test all serialized source modes. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Data/PlayLoader.cs:221` | A failed suggestion fetch marks a suggestion selected while the recording is still displayed, so toggling cannot retry directly. | Fixed in the functionality follow-up: commit suggested selection only with a successfully loaded play; test failure and retry without changing the displayed selection. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Playback/PlayerView.cs:67` | Reused actors can lose the `~` estimated-position suffix because their cached estimation flag remains true after label reset. | Fixed in the functionality follow-up: reset label and cached state together; test switching between clips that reuse an already-estimated actor. |
| ℹ️ Minor | `packages/replay-engine/hindsight/Assets/Scripts/Playback/PlayTimeline.cs:269` | Explicit carrier IDs can pull an incomplete pass's dead ball back toward a player's hands after arrival. | Fixed in the functionality follow-up: return no holder/zero weight for dead-ball frames; test incomplete arrivals with carrier IDs and preserve completed-pass possession. |
| ℹ️ Minor | `packages/tracking/gridiron_tracking/hindsight.py:370` | A truncated existing index raises a JSON parse error and prevents all subsequent regeneration. | Fixed: regenerate from tracks when the old index is invalid, preserve metadata when valid, and atomically replace the index. Both metadata preservation and damaged-index recovery are tested. |

## Fixes already made during integration checks

- Detached local API launch survives the launcher shell exiting.
- Repeated upload content reuses its source/cache and an active analysis ticket.
- Concurrent uploads publish only validated files; interrupted writes cannot
  enter the deduplication/source namespace.
- Browser job resume does not depend on the recorded library being available.
- Damaged replay indexes can be regenerated and replacements are written atomically.
- Actual Unity compilation fixes the ambiguous `PackageInfo` reference.
- Recorded play metadata survives index re-export; native result cells no longer
  fabricate zero-yard results for absent metadata.
- Legacy simulation entries are separated from the recorded library; receiver
  metadata no longer claims an estimate merely because Unity initialized an empty
  JSON object.
- MPS inference memory budget and unused-cache cleanup are configurable and tested.

These fixes are distinct from the unresolved work listed above. The release gate
stays closed until the P0/P1 acceptance checks pass.
