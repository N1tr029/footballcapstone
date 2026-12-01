# Desktop review and tracking fixes — November 29

The application now includes separate Data and Video uploads sections, a Settings & help screen,
local model setup, upload progress and recovery, an observed-versus-retained roster inspector, same-clip what-ifs,
original-footage preview, and a generic CC0 stadium. This remains a video-review application.

## Functional changes

- Kit identity determines team colors even when offense and defense are unknown. The
  refreshed Michigan automatic example retains 22 identities, 11 on each team.
  The application does not create unseen athletes just to display 11 versus 11.
- Legacy tracks exceeding 22 identities or 11 on one team are refused as field replays.
  Library repair actions rebuild them automatically using SAM2 and no manual hints.
- Saved automatic examples can run the shared Suggested endpoint. Unsupported clips
  retain replay access with an explanation. Alternatives remain labeled model estimates.
- Walking uses distance-based animation sampling, including stable pause/scrubbing. Held
  and final positions become idle. Nearby opposing tackle participants receive contact
  poses; a tackle no longer causes an invented fumble. Tracked coordinates stay unchanged.
  These are playback poses, not video-derived full-body motion capture or collision physics.
- The local backend can be bundled with the application. Per-user uploads/jobs/models stay
  outside the install, model setup is resumable, and installed APIs reject foreign origins.
  Mac OCR uses a bundled native Vision helper; Windows/Linux vision uses local Ollama.

## Validation

The November 30 [UI audit and source-clarity changes](ui-audit-2026-11-30.md) add persistent game/video and play/clip context, parent-video grouping, direct POV/follow controls
and a dedicated Suggested play action. The UI/API
regression suite passed **91 tests**; final native Mac and browser navigation checks passed.
That UI change has not received a new CodeRabbit review; its external submission is awaiting permission.

- Latest tracking/model/API regression suite: **645 passed in 81.40 seconds**.
  Final targeted ball/export checks: **72 passed**.
- Unity release-mode Mac and Windows builds succeeded with data/timeline/loader checks.
- Frozen Mac backend smoke check passed without a repository interpreter: 122 served plays,
  22-player Michigan example, static browser assets, a real 69-frame Suggested forecast,
  real detector inference, multipart upload and H.264 preview conversion.
- Native checks: library search, distinct video team kits, replay controls, video Suggested
  with the illustrative ball path, and actual/what-if switching. The two Drive 7 cards
  explicitly distinguish their receiver comparisons and actual results. Browser comparison
  also works against the packaged service; legacy roster refusal/repair was checked earlier.
- The older Michigan track was rebuilt automatically: 46 fragmented IDs became 22 fixed IDs
  (11 per team), with no new IDs after the anchor. Single-player backward recovery accepted
  6 of 9 checks, filled 60 missing samples and corrected 4 misplaced samples; crossing checks
  corrected 2 more. Unsupported pass evidence remains blocked.
- Packaged-native upload completed successfully in **1,380.86 seconds (23 minutes)**
  with fresh tracking/calibration caches and cached Qwen weights: 19 IDs on every one
  of 62 frames, teams 8/11, 837 observed and 341 estimated samples. Five of six individual
  reverse checks were accepted, restoring 16 missing samples and correcting one drifted
  sample. The consistency audit found no roster/team changes, capacity violations,
  nonfinite positions or excessive display steps (maximum 1.204 yards at 10 Hz).
  The app and browser resumed the accepted ticket across an app restart. No supported
  airborne ball association was found, so model review remains unavailable.
  Cold analysis speed remains a release concern. Fresh upload checks caught and fixed
  a Mac bundle-relative startup path error and omitted TorchVision 0.29 native libraries.
  Both platform builds now require a real detector inference pass before packaging succeeds.
  Final native preview checks also found stalled paused/HTTP source seeking. The
  local-file/decoded-frame fix passed native Mac start/middle/end seeking, backward
  seeking after the end, and play/pause synchronization on November 30.
  Source updates wait for the actual decoded frame rather than seek completion alone.
- A second fresh native upload (SF–Seattle pass, 9.6 seconds) completed automatically
  without calibration, identity or pass annotations. It retained 22 identities on all
  97 frames (11 per team), recovered ten missing source samples and corrected six
  misplaced samples. Replay, selected p03 POV/Follow, its own Suggested forecast and
  same-clip return passed on the Mac; the browser comparison also passed. The queue
  resumed across a low-battery OS restart, so elapsed time is not a clean benchmark.
  Suggested remains a low-confidence estimate; jersey numbers did not reach consensus.
  See the November 30 UI audit for the full evidence and observation/estimate counts.
- Windows backend CI passed detector inference, API/model, upload, H.264 preview,
  separate libraries, filename persistence and retrospective ball correction checks at
  commit `cc022c7` (run `46504560568`). A real Windows GUI launch remains
  a separate acceptance check.
  Publisher signing/notarization and clean-computer first-run downloads remain unverified.

## CodeRabbit review

CodeRabbit raised **13 issues: 3 major and 10 minor**. All were addressed in source.
The review covered 50 source/configuration files, including the new helpers, excluding
baked Unity artifacts. Later packaging/guard/workflow/source-preview additions were validated separately;
native source-scrubbing acceptance passed on November 30.

### Major

| File | Impact | Fix |
|---|---|---|
| `apps/api/api/video.py` | Reanalysis could reuse a run holding old settings. | Store the complete spec snapshot in the job identity and execute that snapshot; identical requests still deduplicate. |
| `Assets/Scripts/Editor/StadiumSetup.cs` | Rebuilding could delete a usable prefab and break its identity. | Preserve the existing prefab; first-time construction validates the imported model. |
| `Assets/Scripts/UI/VideoUploadPanel.cs` | Windows filename field could not be marshalled. | Allocate/read/free an unmanaged UTF-16 buffer. |

Unity paths above and below are under `packages/replay-engine/hindsight/`.

### Minor

| File | Impact | Fix |
|---|---|---|
| `apps/api/api/video.py` | Managed weights could replace an explicit custom path. | Preserve absolute paths; resolve bundled/default references only. |
| `Assets/Scripts/Playback/PlaybackController.cs` | A hidden tackle carrier could retain the ball. | Require current player visibility. |
| Same | Zero fall lead could send NaNs to the animator. | Use an instantaneous transition when lead time is zero. |
| `Assets/Scripts/Playback/TeamColors.cs` | Case variants of Unknown consumed a team slot. | Compare sentinel names without case. |
| Same | Custom Team Red/Team Blue aliases could receive one kit. | Match synthetic aliases exactly; use the custom-club palette otherwise. |
| `Assets/Scripts/UI/SourcePreview.cs` | Queued seeks could lag behind replay. | Keep a seek-completion flag and submit the newest target after completion. |
| `registration/ollama.py` | Truncated responses could leave an unrecorded model resident. | Record the model before requesting generation. |
| Same | Only the last model was unloaded. | Track and unload all retained models. |
| Same | A failed unload discarded its retry identity. | Retain failed model IDs until cleanup succeeds. |
| `registration/local.py` | Reader generation could overlap memory release. | Share the lifecycle lock across MLX and Ollama. |

Registration paths are under `packages/tracking/gridiron_tracking/`.
Tests cover spec revision races, custom/bundled weights, malformed rosters, color groups,
failed writes, model unload failures and reader/release synchronization.

## What-if clarity and video playback

Automatic ball tracking now checks the complete candidate sequence, allowing later
observations to overturn an earlier ball detection or carrier guess. Short supported
gaps are rebuilt from both ends and labeled interpolated; unresolved intervals stay
unknown. Saved-upload replay JSON and BDB rows/CSV apply the same revision while keeping
raw tracking available. See [ball consistency validation](ball-consistency-2026-11-30.md).

The native **Show suggested play** action now reviews the selected recording instead of switching
to the unrelated BUF–LA example library. **Back to original**, the inspector action and **S** keep
the same clip identity. Unsupported uploads remain selected and show an explanation;
example footage is available through **Settings & help → Try an example video**. Unity loader
regressions cover a non-default uploaded clip, return to its actual recording, and an
unavailable review that makes no alternative request and preserves the source/selection.
Mac native acceptance confirmed the Oregon upload's explanation without changing clips,
the SF–Seattle video's own model alternative, and return to that same SF–Seattle recording.
Both platform release builds passed the expanded loader verification on November 30.
Evidence: `runs/demo/native-upload-what-if-context.jpg` and
`runs/demo/native-supported-what-if-context.jpg`. Windows GUI acceptance remains outstanding.

The Data library filters to original plays eligible for a receiver comparison.
Suggested play remains attached to that original play. The replay badge identifies
Original play versus Suggested play; model estimates remain separate from actual results.

Native video previews download an atomic, cached H.264 copy of the analyzed source window
to a temporary local file before decoding.
This handles VP9 footage that the Mac native decoder cannot read directly and keeps the
trimmed preview aligned to the replay's snap reference.

Video Suggested forecasts include an explicitly illustrative ball path to the suggested
receiver. Player forecasts and model scores are unchanged. Flight timing and a catch
outcome are not predicted; the JSON marks the path as model_alternative_path and records
this limitation in provenance and review notes.

## Preview artifacts

- Apple Silicon Mac: `runs/demo/Hindsight-Mac-AppleSilicon-preview.zip` (778,087,086 bytes).
- Windows x64: `runs/demo/Hindsight-Windows-x64-preview.zip` (644,402,953 bytes).
- Both archives passed CRC checks and contain the platform-specific local service.
  The Windows archive combines the local Unity player with the successful Windows CI backend.
- SHA-256 values are recorded in `runs/demo/desktop-preview-artifacts.json`.
  No repository `.env`, uploaded source footage or multi-gigabyte Qwen weights are included.

Source playback uses decoded-frame readiness separately from seek completion, following
[Unity's video event lifecycle](https://docs.unity.com/en-us/engine/6000.0/script-reference/unityengine/video/videoplayer).
A preview has at most one download/seek in flight; source switches invalidate stale work.
The file-backed download avoids retaining the full video body in managed memory.

## Remaining release actions

1. Reduce the 23-minute cold analysis time while checking identity/foot-position accuracy.
2. Exercise the Windows GUI, native chooser and an actual Ollama-backed upload on Windows.
3. Verify fresh-machine model downloads; finish publisher signing and Mac notarization.
4. Extend held-out football-clip accuracy measurements. Constant roster size alone does
   not prove that the underlying player identities or field coordinates are correct.
