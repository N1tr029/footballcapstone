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

Current Data coverage is 72 recommendations: 67 with animated comparisons and
five written recommendations. Decisions are 51 original-target-supported, 11
different-receiver suggestions, five run considerations and five pass-next-time
suggestions. These are retrospective heuristics; a failed run does not establish
that a pass would have been better.

The remaining **43 Data plays** (28 runs, six scrambles, nine sacks) have no model
review. These need broader model support, not more buttons or invented matches.
Michigan and Oregon clips also remain blocked where automatic ball/team/snap
evidence is insufficient. The automatic SF–SEA example and accepted SF–SEA upload
are reviewable. No tracking-quality threshold was relaxed to increase availability.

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
