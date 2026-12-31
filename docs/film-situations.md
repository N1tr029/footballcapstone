# Film situations · December 14, 2026

Open the [situation panel](film-review.md#review-the-game-situation) from the down and distance in the desktop toolbar. The scoreboard, field spot and defensive movement have separate evidence requirements. A coach can correct the inputs. The call is a local coaching prompt. It does not establish a coverage assignment, the original protection call, an open receiver or a predicted result.

## What the desktop read

On the fifth Oregon–Washington State highlight, three frames agreed on third and goal. The clock at the estimated snap was 3:08 in the second quarter. The scoreboard showed Washington State leading 13–0 with possession. The formation placed the ball about six yards from the goal line. The app followed nine defenders through the opening movement. Two crossed the line. One inside defender moved from roughly a yard on the defensive side to a yard into the backfield.

The adjustment was to check whether the guard and center could work together inside, then read a quick slant at the goal line with a flat route underneath. The film question is whether the defender beat a block or came free. Crossing the line alone cannot answer it.

The desktop test opened the original upload at source frame 7480, restored the automatic values after an edit, jumped to frame 7546, showed a box around the observed defender, returned to the snap and checked that the box cleared outside the observation window. The saved rep kept the situation and movement. A separate test checked manual corrections, undo, CSV transfer, reopening offline and isolation between loops.

## Fresh uploads

The [three-upload desktop check](calibration/film-situations-upload.json) used fresh local libraries. The app showed these times from file selection for first picture and split view. Job time counts background processing. The Oregon upload overlapped other local checks, so it cannot isolate the cost of the feature.

| Film | First picture | Job | Split view | Result |
|---|---:|---:|---:|---|
| SF–Seattle excerpt | 0.247 s | 15.917 s | 18.133 s | 1st & 10, own 35, Q2, 13:27, trailing by three |
| UCF kickoff | 0.220 s | 7.977 s | — | Film only, 24 image tracks, no scoreboard or defensive call |
| Oregon–Washington State highlights | 0.263 s | 155.152 s | 162.623 s | Eight 3D replays in ten shots. Seven of the eight yielded down and distance |

The median scoreboard stage took 0.482 seconds across the nine field replays. The kickoff had no 3D handoff, so the split-view benchmark classified it as film-only. After adding the defender outline and correcting third-and-goal clock guidance, the [final packaged player](calibration/film-situations-final.json) processed SF from scratch again. Film opened in 0.267 seconds and the job took 15.807 seconds. The player displayed first and ten and jumped to the observed movement in split view.

## Rechecking the previous library

The [saved-window audit](calibration/film-situations.json) read the original video again using the saved camera maps, snap estimates and player tracks from the earlier 11-upload run. This is a separate availability check. Two recordings had no shot. The set includes two excerpts from longer broadcasts and several views without scoreboards.

| Evidence | All 39 shots | 28 field replays |
|---|---:|---:|
| Down and distance | 23 | 22 |
| Game clock | 22 | 21 |
| Offense score margin | 14 | 14 |
| Down and distance with a movement-based adjustment | 7 | 7 |

All seven movement reads identified penetration. Two duplicate excerpts leave five distinct plays. The outside retreat and lateral movement branches passed controlled tests but have no positive example in this film set. No staff-labeled coverage or play-call accuracy benchmark was available. These counts measure how often a read was produced.

Of the 21 replays without a movement read, six lacked a reliable line, five had field alignment warnings, three had an unclear offensive front and one lacked a timed snap. Six showed no qualifying movement. The app keeps situation-only prompts separate from tracked adjustments.

## Local evidence rules

- The OCR helper examines up to three nearby source frames in a broadcast band. It checks the upper band if the lower band is inconclusive. Two distinct frames must agree on down and distance. A conflicting graphic invalidates that read. The game clock can stop or count down. Margin needs repeated matching scores and a supported possession indicator.
- The field calculation normalizes the offense to move toward increasing x. It checks the graphic against available line geometry. A goal-to-go read is preserved even when the spot is unknown.
- The defensive read uses the prepared observations before replay smoothing. It requires a timed snap, consistent possession, a usable offensive front, at least five observed players on each side at alignment and at least four sustained defender tracks. It stops at a known release, fumble, sack or tackle and uses at most 1.1 seconds after the snap.
- The outline uses actual source boxes near the displayed frame. Hidden feet, missing observations and replay-only estimates cannot create a marker. The manual correction changes the coaching inputs. It does not rewrite the measured tracks.

Run `python -m scripts.audit_film_situations PATH_TO_DESKTOP_BENCHMARK` in the project environment to repeat the saved-window check. For fresh desktop benchmarks, set `HINDSIGHT_CHECK_SITUATION=1` with shot verification to capture the panel and test the jump.
