# Reviews and user-selected what-ifs

The unit of selection is a **play**, in either Data or Video uploads. A comparison
must retain the original game/play IDs, clip and source-video mapping. Model
suggestions and choices made by the user are separate actions.

Data reviews previously depended entirely on saved `suggested_plays.jsonl`
exports. Missing exports now use the shared runtime coordinate model and decision
engine. Saved exports remain authoritative. The bounded cache keys the source
file and fitted model timestamps; replacing either invalidates the result. This
supports additional indexed plays without a game allowlist or an export step.
The fallback is a retrospective separation heuristic, with provenance identifying
`coordinate_model_runtime`; it is not a causal estimate of a play's outcome.

The bundled 115-play Data audit found 67 reviewable passes: 52 support the actual
target, 13 suggest another receiver, and two suggest considering a run. The old
exports covered 55 passes. An unchanged verdict says **Suggested play matches
actual play**. Video verdicts now also honor the actual model call instead of
converting every nonzero alternative receiver into a recommendation.

**Explore other what-ifs** offers eligible offensive receivers and an existing
carrier run to the left, upfield or right. These are explicitly user-selected
illustrations. The original replay and model verdict are retained separately.
On passes the ball intercepts the chosen receiver's existing route at a bounded
speed. On runs only the existing carrier changes path, with capped speed and
acceleration. Other players keep their original paths, including tracking
estimates. Run illustrations stop near contact, boundaries or after three
seconds. No catch, tackle, defensive reaction, score, EPA or win probability is
predicted. A run verdict can use the same illustration, labeled as an unscored
display of the model's call rather than a learned run trajectory.

The Data audit generated 335 receiver illustrations and carrier runs for 112
plays. Three plays lacked a reliable starting point. Automatic SF–SEA footage
and the previously uploaded SF–SEA clip also support both choices. Michigan and
Oregon examples with insufficient field/team/ball evidence remain blocked;
creating an illustration never upgrades their analysis readiness.

## API additions

For Data use `/plays/{id}`; for uploads use `/video/clips/{name}`; for checked
examples use `/video/examples/{name}`. Each supports:

- `GET {prefix}/what-if/options`: availability, reason, carrier, receiver roster,
  pass/run availability and starting frame ID.
- `POST {prefix}/what-if` with `{ "kind": "pass", "playerNflId": 42489 }` or
  `{ "kind": "run", "direction": "left" }`.

Responses use the existing `to_play_json`/Hindsight schemaVersion 1 replay shape.
The additive `scenario` block declares `author` (`user` or `model`), `kind`,
`playerNflId`, `direction`, `title` and `assumptions`. `simulated` is true;
`suggested` remains false for user choices, and no model `recommendation` is
attached to them. `simulationStartFrameId` identifies the branch. Earlier frames
are unchanged. Original post-branch events and outcome claims are removed.
Source files are never overwritten by a scenario.

## Published preview

[Mac and Windows downloads](https://github.com/N1tr029/footballcapstone/releases/tag/v0.2.0-preview.20261130.2)
use player source `c29fe0a` and frozen-service source `e882055`. Both archives passed
integrity and packaged-source checks. GitHub's digests matched the local files;
the release page and both public download links returned HTTP 200. Native play 80
also passed its run-only menu and same-play carrier-run check.

- Mac SHA-256: `c99fd74be48c0f63190381c626734b37a23bb53f4c33b346ddb0b96344af5865`
- Windows SHA-256: `d8e7fd1a12bc09f771dd6c65537ee1a407b5792e6b0a5a0f8bb880f6b945de0c`

The later [Suggested play availability fix](suggestion-availability-2026-11-30.md)
restores five written recommendations and preserves canonical saved verdicts during
runtime animation generation. Its current coverage supersedes the earlier counts
above; the `.2` release and checksums remain historical.
