# Automatic field registration

`gridiron_tracking.registration.auto_field.estimate_field` estimates a field map
from a short continuous sideline shot using OpenCV and NumPy. It uses only the
supplied pixels and an optional field level. It needs no API key or model
download.

```python
from gridiron_tracking.registration.auto_field import estimate_field, FieldNotFound

try:
    estimate = estimate_field(frames)  # {source frame index: uint8 BGR image}
except FieldNotFound:
    # Keep positions in image space or request field landmarks.
    estimate = None

if estimate is not None:
    spec.register.mode = "pinned"
    spec.register.homography = estimate.matrix  # field yards to source image pixels
    spec.register.level = estimate.level
    spec.register.frame = estimate.frame
    spec.register.propagate = True
    spec.register.resnap = False
```

Pass up to five full-resolution frames spread across the shot. The estimator
chooses a source frame with credible markings. When the level is already
known, pass `level="nfl"`, `"college"` or `"high_school"`. The caller is
responsible for camera propagation and for reporting `estimate.warnings`.

## Reading the result

- The field mapping uses x increasing to screen right and y increasing toward
  the bottom of the screen. The viewing angle cannot identify possession.
- With `relative=True`, one central stripe is placed at x=60 by convention.
  Distances and displacements can be measured within the calibrated view.
  The real yard number, goal distance and left/right team direction remain
  unknown. A unique complete run of all 21 stripes from goal to goal can
  establish the absolute origin. The estimator does not read printed digits.
- `rms_yards` measures consistency of the observed paint and the fitted map.
  It is sensitive to line placement and optical distortion. It cannot validate
  an absolute origin or the identity of a person.
- `FieldNotFound` means there was too little evidence for a safe map. Retain
  pixel coordinates in this case and withhold speeds or distances in yards.

## Geometry and rejection checks

The estimator finds white paint supported by surrounding turf, fits long
line centers through partial occlusion, then looks for a regular family of
five-yard stripes converging in perspective. These stripes constrain the
longitudinal axis. They also determine the projective denominator shared
by both coordinates.

Compact dashes must form long rows with one-yard spacing. Candidate levels
are tested against the projected tick height, a square-pixel camera model and
any independent sideline evidence. A thick border is measured at the grass
edge. When the hash rows extrapolate poorly to that boundary, a joint fit
checks both center-aligned and tip-aligned ticks. Two clear boundaries can
instead constrain the cross-field axis using the common field width.

Competing estimates with similar support and incompatible scales, conflicting
frame-level votes, insufficient stripe extent and excessive residuals are
rejected. A cropped end-zone camera, large scoreboard graphic, snow, strongly
faded turf, camera cut or distant unresolved markings can all prevent a fit.

## Checks

Run `python -m pytest tests/test_auto_field.py -q` from `packages/tracking`.
The generated views exercise distinct camera angles, field levels, cropped
sidelines, JPEG compression and partial occlusion. The comparison probes
visible turf between stripes and allows only a whole-stripe translation for
relative maps.

| Local evaluation | Observation |
| --- | --- |
| Studio Drill, frames 0, 24 and 47 | Six stripes. Four supplied landmark readings per frame had 0.025–0.026 yd RMS error. |
| Studio Scrimmage, frames 0, 24 and 47 | Ten stripes. Four supplied landmark readings per frame had 0.015–0.018 yd RMS error. |
| [ECU at NC State, 2008](https://commons.wikimedia.org/wiki/File:2008_ECU_NC_State_football_snap.jpg), photo by JazonBladen, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) | Six stripes. College inferred from a single 1280×960 image. About 0.36 yd RMS against 17 manually read stripe intersections after aligning the longitudinal offset. |
| [Bears vs. 49ers, 2024](https://commons.wikimedia.org/wiki/File:Bears_vs_49ers_2024_pre-snap.jpg), photo by ZappaOMatic, CC0 | The tight view lacked a usable stripe family and was rejected. |
| [UVA game film](https://commons.wikimedia.org/wiki/File:UVA_Football_Game_1950s.webm), John Dudley, CC0 | The faded goal-area sample lacked sufficient turf color and visible markings. Automatic registration was declined. |

The Studio landmarks were used solely for evaluation. The real photograph
check used the same painted lines that informed the fit and was used during
development. The photographs are external to this package. These checks do
not establish tracking accuracy for a full game, guarantee 22 visible players,
or measure how often the method works across different stadiums.
