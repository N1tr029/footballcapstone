# Desktop application integration

Stream 5 of [docs/roles.md](../../docs/roles.md): the app shell, the moment browser,
the What-If view, onboarding and distribution.

The current desktop shell is the Unity app in
[`packages/replay-engine/hindsight`](../../packages/replay-engine/hindsight), with
recorded/video/receiver libraries and native Mac upload picking. A companion local
browser review desk is served by `apps/api/api/demo.py`. There is no second app
implementation in this directory. Launch instructions are in
[running the demo](../../docs/running-the-demo.md).

The Mac development app builds and runs. It still needs the local Python API and
models; onboarding, managed backend/model setup and Mac/Windows distribution are
unfinished. The [project audit](../../docs/project-audit-2026-11-29.md) gives the
release gates and implementation order. The application reviews video; graphical
improvements do not add playable football.

## What it would consume

Three shapes, and nothing else — the rule in roles.md is that a stream may depend on
the contracts and never on another stream's internals.

**A `PlayTrack`**, for anything that draws a play: `meta`, `roster`, `frames[]`, each
frame a time plus a map of player id to `{x, y, s, a, dir, o, o_source}`, a ball, and
events. Yards, x downfield 0–120 with the offense attacking +x, y across 0–53.3.
Angles in degrees, **0 along +x**. The validator is written in both languages and a
test holds them identical:
[`contract.js`](../../packages/replay-engine/prototype/engine/contract.js) and
[`contract.py`](../../packages/tracking/gridiron_tracking/contract.py). Call it on
anything before drawing it.

Four producers, one shape: the hand-authored fixture, the vision pipeline, the play
model's counterfactual, and the Unity app's own exporter via
[`gridiron_tracking.hindsight`](../../packages/tracking/gridiron_tracking/hindsight.py).

**A `Recommendation`**, for the What-If panel — see
[`recommendation.py`](../../packages/counterfactual/gridiron_counterfactual/recommendation.py).

**A `PlayState`**, for the situation at the snap. Not written. Stream 4 owns it, and
in the meantime the situation fields ride through `PlayTrack.meta`.

## Two things any UI here must not do

**Do not draw a simulated play without saying so.** `provenance.coordinates.simulated`
is `true` on every counterfactual, `simulated` is a top-level flag in the Unity
document, `oSource` is on every player frame, and `meta.simulated_from_t` on a joined
play says the time after which nothing happened. A viewer scrubbing across that join
has no other way to know.

**Do not render an absent number as a zero.** `expected_value` and `win_prob_delta`
are `null` in the call-outcome review, and `assumptions[]` says so in words. The
separate receiver review supplies its own estimated completion, expected-points
and win-probability results; do not substitute them for absent call-review values.
Plotting `null` as zero turns "we did not model
this" into "we modelled this as no change", which is a different and much worse claim.
