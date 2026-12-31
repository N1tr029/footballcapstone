# Retrospective ball consistency

Uploads now reconcile ball evidence across the full clip before publishing positions.
The earlier streaming filter could commit to the first ball candidate or jump between
independent carrier-classifier guesses. In Uploaded play 1, adjacent guesses moved
about 13.5 yards in 0.1 seconds and immediately jumped back.

The correction selects a time-ordered path through all available detector candidates
and carrier guesses. It considers speed, elapsed time, source and confidence. Stable
surrounding or later motion can invalidate an earlier isolated point; the selection
then considers other candidates for that frame. This is a deterministic temporal
consistency heuristic, not a language-model assertion that a hidden ball was seen.
Saved tracks do not retain per-frame classifier scores; their revisions use fixed
source weights. A coherent carrier path still does not prove possession.

Short compatible gaps use both accepted endpoints. Replacements are marked
`interpolated`; open-ended predictions are `coasted`. Neither becomes a direct detection.
Two distant carrier guesses do not create an unseen pass. Long or unresolved gaps stay
unknown. Accepted pass/review possession paths are constructed separately; raw airborne
sightings are checked before automatic pass endpoint inference.

The new-upload render path runs the check automatically. Opening an older saved upload
also revises its unconfirmed guesses in replay JSON and BDB row/CSV exports, without
rewriting the original raw track or requiring annotations. BDB retains source field
direction while replay JSON may normalize it, so corrected coordinates can be mirrored
between formats. The exact 18-column BDB schema is unchanged.

Audit locations:

- Replay JSON: `provenance.ball.consistency`.
- BDB manifest: `ballConsistency`, with per-frame sources in `ballSourcesByFrame`.
- Original upload data: `/video/clips/{name}/track/raw`.

The audit records accepted/rejected counts, rejected coordinates and reasons, thresholds
and filled-frame counts. Legacy-track revisions retain original ball positions there.
Versioning prevents the same saved result from being revised repeatedly. Ground-plane
projection and camera calibration remain limitations; this does not prove identity or
recover a ball hidden in every frame.

Validation on November 30:

- Full regression suite: 645 tracking/model/API tests passed; final targeted checks: 72.
- Tests cover a wrong initial high-confidence detection, a false midpoint below the
  speed limit, a false carrier hop, choosing the correct alternative candidate,
  genuine fast throws and sustained turns, long gaps, invalid coordinates, idempotence,
  and API/BDB correction with raw-data preservation.
- Reopening the existing Oregon upload rejected 8 of its 14 carrier guesses and filled
  1 short gap. The result has 7 positioned frames; the rest remain unknown. Maximum
  consecutive positioned movement is about 1.25 yards at 10 Hz, versus about 13.47 yards
  before correction. No manual annotations or new player tracking were used.
- The upload still lacks a supported visible pass, so a what-if remains unavailable.
  Preserving uncertainty takes precedence over filling the replay with false positions.
- Local evidence: `runs/demo/ball-consistency-upload.play.json` and
  `runs/demo/ball-consistency-upload-audit.json`.
- The rebuilt frozen Mac service passed real detector inference, multipart upload,
  source-preview conversion, the existing 69-frame what-if, and the new correction
  acceptance case through both public formats. The installed API returned the same
  8 rejected guesses and 1 repaired gap for the actual saved upload.
- Native Mac replay acceptance confirmed frame 26 is labeled `interpolated` and the
  former teleport at frame 40 is unknown. Screenshot:
  `runs/demo/native-ball-consistency-interpolated.jpg`.
- The Windows frozen service passed the same detector, upload/preview, model and
  ball-correction acceptance checks in
  [CI run 46450462213](https://github.com/N1tr029/footballcapstone/actions/runs/46450462213).
  Its first attempt encountered an FFmpeg package-server timeout; the retry succeeded.
  A real Windows GUI launch remains a separate release check.
