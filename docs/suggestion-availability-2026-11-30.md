# Suggested play availability

The priority is actual recommendation coverage in Data and Video uploads.
Manual what-if illustrations do not fill gaps in model coverage.

The audit of the bundled 115 Data plays found 48 without an animated suggestion:
33 runs, six scrambles and nine sacks. Five of the runs already had real saved
recommendations (`suggest_pass_next_time`) that the clients hid because no
alternate tracking replay existed. The clients now expose these as **Read
suggested play**, with the actual recommendation, evidence and caveat. The
original remains selected; no alternative trajectory is fabricated.

`GET /suggested` adds `reviewOnly` and `caveat`. `reviewOnly: true` means a written
verdict is available through `/plays/{id}/recommendation` and has no animated
`/suggested` replay. Clients must not equate absence of animation with absence of
a recommendation. The five restored plays are 933, 1736, 2506, 2839 and 3362.

Generating a missing animation also preserves an existing saved verdict. The
runtime coordinate model may supply a continuation, but must not silently change
the canonical recommendation already returned by `/recommendation`. Cache keys
include that report. One malformed play or unavailable runtime dependency no
longer hides other valid suggestions from the entire list.

At the time of this November 30 audit, Data coverage was 72 recommendations: 67
with animated comparisons and five written recommendations. Decisions were 51
original-target-supported, 11 different-receiver suggestions, five run
considerations and five pass-next-time suggestions. These are retrospective
heuristics; a failed run does not establish that a pass would have been better.

The then-uncovered **43 Data plays** (28 runs, six scrambles, nine sacks) had no
model review. The December 1 update below records the added spatial coverage.
Michigan and Oregon clips remained blocked where automatic ball/team/snap
evidence was insufficient. The automatic SF–SEA example and accepted SF–SEA upload
were reviewable. No tracking-quality threshold was relaxed to increase availability.

## Validation

- 111 API tests passed, including written-only recommendations, stored-verdict
  consistency, cache invalidation, orphan-report exclusion and per-play failure
  isolation.
- Both Unity builds passed data, timeline and asynchronous-loader regressions,
  including written-only catalog ownership and exclusion from animated navigation.
- The final frozen Mac service passed real detector inference and API smoke checks.
  The [Windows service CI](https://github.com/N1tr029/footballcapstone/actions/runs/46568394150)
  passed the corresponding packaged checks.
- In the final Mac app, Data play 933 displayed **Read suggested play**, its saved
  reason and caveat. **Back to this play** kept the same original selection. The
  browser companion displayed the same written recommendation beside the original
  replay. Windows GUI acceptance remains outstanding.

## Remaining coverage work

A separate pre-release decision path is needed for sacks and scrambles: identify
an observed decision frame before pressure/contact, compare visible eligible
receivers and a carrier-run option, and validate those comparisons on held-out
plays. The pass-flight coordinate model cannot be made applicable by inventing a
throw or landing point. Runs need a run-specific comparison with defensive
interaction; unsuccessful-yardage rules alone do not establish a better call.

For uploaded plays, improve automatic ball/pass evidence and roster verification
on the failing Michigan/Oregon cohorts before enabling model review. Re-run the
same readiness checks after recovery, and retain the actual blocker if evidence
is still missing. The accepted SF–SEA result does not establish coverage for
these other camera angles or uniforms.

## Download

The [Mac and Windows preview](https://github.com/N1tr029/footballcapstone/releases/tag/v0.2.0-preview.20261130.3) contains the tested fix. Player and both local services were built from
`a7bd4d05fec879c7afe7920ed9171505c74ce229`. Hosted sizes and SHA-256 digests matched the local
archives before publication; both public downloads returned HTTP 200.

- Hindsight-Mac-AppleSilicon-preview.zip: `59548616532ab9ca8dcd58ef2522f28a36bb6bb0580736b50fa2a71bbf942382`
- Hindsight-Windows-x64-preview.zip: `2ad8a14eb77fa99fbd205d7b36096b863ba454f685b9f419b396cf911abec922`

## Broader call-review feasibility

`scripts/evaluate_call_review.py` checks a proposed pre-snap run/dropback EPA
fallback using the local BDB 2025 play-by-play. Training used 12,546 plays from
107 games in weeks 1–7, excluding the bundled demo game. Evaluation used 3,275
plays from 28 separate games in weeks 8–9. Only down, distance, field position,
quarter, clock and the proposed call entered the estimator. Sacks and scrambles
remained dropbacks; their result was not used as a predictor.

The candidate reduced mean squared error by only **0.17%** against the training
mean for each call. A bootstrap that resampled entire held-out games gave a 95%
interval of **−0.00531 to 0.01308** for absolute MSE improvement. It failed the
minimum accuracy gate (2% improvement and an interval above zero). The complete
report is `packages/counterfactual/reports/call_review_feasibility.json`.

This experiment does **not** enable additional recommendations or change the
published desktop app. Even a better factual EPA predictor would still need
validation of call comparisons: observational selection depends on personnel,
opponent and intent. This failed fallback cannot fill the 43 coverage gaps.

## Update — December 1, 2026

The 43 previously uncovered recorded plays now have an automatic review path.
The current play index exposed 51 unsaved, real plays; the other eight had usable
pass events and went through the existing pass model. The new short-movement
review returned results for all 43 plays in the run/scramble/sack gap:

- 29 run-lane comparisons and 3 earlier-pass-window comparisons, each with a
  short illustrated continuation.
- 11 written reviews where no alternative cleared the model's uncertainty
  margin. These keep the original replay selected and do not create a fake
  continuation.

The short-movement model was trained on 12 games and held out four entire games,
including the bundled demo game. With 0.2-yard input-position noise, its mean
short-horizon position error was 1.71 yards versus 2.03 for constant velocity
(15.8% lower overall; 13.2% on runs, 16.1% on scrambles and 13.7% on sacks).
That validates short factual movement forecasts; it does not validate catches,
defensive reactions, tackles, yards gained or the outcome of changing a play.

The suggested-play list and per-play API now compute and cache missing reviews
on demand. Upload readiness first uses pass-flight review when it can identify a
pass; otherwise it tries the spatial review. Browser and Unity clients distinguish
an illustrated estimate from a written-only review.

The spatial upload path keeps the field, team-side and stable-carrier checks.
The checked Michigan clip still fails athlete/official verification, and the
Oregon clip still lacks a consistent carrier with its current roster. Those
clips remain replayable and explain why model review is unavailable; their
tracking gates were not weakened. The automatic SF–SEA pass clip remains ready.

These source changes are not in the previously published Mac/Windows preview
archives. The desktop binaries need to be rebuilt before this coverage reaches
downloadable installs.
