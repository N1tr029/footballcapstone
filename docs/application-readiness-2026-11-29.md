# Desktop review and tracking fixes — November 29

The application now includes a searchable library/onboarding screen, local model setup,
upload progress and recovery, an observed-versus-retained roster inspector, Suggested,
original-footage preview, and a generic CC0 stadium. This remains a video-review application.

## Functional changes

- Kit identity determines team colors even when offense and defense are unknown. The
  Michigan automatic example retains 21 identities: 11 Team A, 9 Team B and 1 unassigned.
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

- Full regression suite: **631 passed in 75.62 seconds**.
- Unity release-mode Mac and Windows builds succeeded with data/timeline/loader checks.
- Frozen Mac backend smoke check passed without a repository interpreter: 122 served plays,
  21-player Michigan example, static browser assets, and a real 69-frame Suggested forecast.
- Native checks: library search, Michigan's distinct kits/21 retained players, replay
  controls, and switching Suggested back to Original. Browser checks: model comparison
  and the legacy Michigan roster refusal with an enabled repair action.
- A real automatic repair of the older Michigan clip and the fresh packaged-native upload
  acceptance test are being completed; their final results belong below before release.
- Windows backend CI and a real Windows GUI launch remain separate acceptance checks.
  Publisher signing/notarization and clean-computer first-run downloads remain unverified.

## CodeRabbit review

CodeRabbit raised **13 issues: 3 major and 10 minor**. All were addressed in source.
The review covered 50 source/configuration files, including the new helpers, excluding
baked Unity artifacts. Later packaging/guard/workflow additions were validated separately.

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
