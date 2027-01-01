# Why the tackle disappears in replay

**Tackles 9 · Movement and player POV audit**

Watch the end of SF vs Seattle from behind #23. In Footwork 8.1, two players tip forward and #3 stays upright. You can see the fall, but you cannot tell who made the runner lose his balance. Looking through the runner's eyes reveals a second problem. An opponent fills the camera while the runner's own arms, chest and point of contact disappear.

The earlier tests let this through. They could find a carrier, an opponent and a time to start falling. They also checked that rewinding gave the same result. A defender could pass all those tests without getting an arm around anyone. **I treated those checks as evidence of a convincing tackle. That was a mistake.**

## What the replay knows

The local library held 11 uploads. Five yielded 27 playable tracked shots. Six yielded no playable shots. None of the 27 tracks carried a tackle or sack event. Only two met the automatic finish criteria, both edits of the same SF play. Those counts describe the input and the trigger. They cannot tell us how many actual tackles the detector missed. The test set needs people to label the other endings, including the plays that end without a tackle.

| SF vs Seattle | Evidence and replay decision |
|---|---|
| 6.80 s | A pass arrival is marked. The replay assigns #23 the ball. An arrival alone does not establish a catch or tackle. |
| 7.80 s | The replay starts the inferred approach. Two defenders close on the runner. |
| 8.10 s | The runner slows. This is the last directly tracked position before a gap. |
| 8.20–8.90 s | #23 is obscured. The animation puts him down at 8.40 s. The timing, grip, knee and fall direction are reconstructed. |
| 9.00 s | #23 reappears close to both defenders. The tracker subsequently predicts his movement. #3 helps in the finish. #21 arrives later and stays out of it. |

The first Windows build missed this finish. A projected step during the gap and the predicted tail after 9.00 s exceeded the old limits. The correction bounds interpolation speed, checks the reappearance against **both** defenders, and allows a short predicted tail near that sighting while the lead stays tracked and close. Tests cover a measured escape and a disappearing lead. A different camera angle could still change this inference.

The next build found the tackle but slid the pile across the turf. The collision solver changed how much it moved the runner the instant he reappeared. The new solver slows the rendered bodies into their landing, keeps the same contact response through the gap and lets the hands release without dragging the hips. It leaves the tracking coordinates untouched.

| SF ending sampled at 60 Hz | Before the landing fix | Final build |
|---|---:|---:|
| Largest post-landing hip step on Windows | 0.546 yd | 0.009 yd |
| Largest post-landing hip step on Mac | 0.616 yd | 0.015 yd |
| Runner's net hip displacement in the last half-second on Windows | 0.985 yd | 0.000 yd |
| Runner's net hip displacement in the last half-second on Mac | 0.653 yd | 0.000 yd |

These are rendered horizontal distances for one runner on two separate analyses of the same play. Both comparisons start at the down cue within a 151-frame capture. Two frames into the landing, the largest remaining hip step on the Mac was 0.008 yards. A still pile can look stiff. It still needs hand release, breathing and individual recovery.

## Direct a tackle in the app

1. Open the original tracked clip in **3D**. Use Sideline or Overhead. Pause at first visible contact while both players are still tracked.
2. Click the runner, choose **Tackled by…**, then click the defender. Check the two tracks and choose **Confirm tackle**.
3. Rewind to just before contact and play through the fall. **Undo tackle** reverses the edit. The local review survives reopening the clip.

This sets one finish per clip. A new review replaces the previous finish. The editor checks for opposing teams, both tracks visible, separation at most 1.95 yards, live play and no conflicting known possession or recorded ending. If the players have merged, step back to the last clear contact. A review changes the local reconstruction only. It does not fill gaps in the footage, change the official outcome or train a model.

## What changed in the animation

The replay now gives the runner and defenders a shared contact time and separate jobs. Recorded events, a reviewed pairing or a conservative inference can start the sequence. For an unmarked run the carrier must be explicit and continuous, with a measured stop and defensive closure. That additional path produced no new finishes in these 27 shots.

| Situation | Motion selected | Labeled test plays |
|---|---|---:|
| Defender meets the runner from ahead | Drive into the pads, fold the near knee and carry the fall through | 24 |
| Defender crosses the runner's path | Wrap from the side and turn the hips into the fall | 20 |
| Defender catches up from behind | Reach from pursuit and trail the runner into the landing | 8 |
| More defenders close on the same stop | Stagger the wrap, drop a helper to one knee and let a third brace higher | 38 |

The selection uses approach direction and closing movement. The same play repeats on every seek. The arm solver aims for the runner's displaced torso after body separation. This helps a defender stay attached when the bodies move apart. Six group finishes selected a third defender. The system supports one runner and up to three defenders. It cannot yet distribute the weight of a pile or simulate a runner fighting through it.

## What the measurements actually show

The labeled regression set is separate from the uploads. It contains 115 plays, including 90 with a tackle or sack. For each of the 90, the pose check sampled seven instants at 50 ms intervals from 0.30 s before the marked end through the end. It measured the shortest 3D distance from either lead elbow or wrist to the runner's hip, lower torso or shoulder joints. Under 0.40 yards counts as close. This deliberately loose test can detect an obvious miss. A forearm passing through a chest can also pass.

| Check | Footwork 8.1 | Tackles 9 |
|---|---:|---:|
| Close arm samples | 388 / 630 | 560 / 630 |
| Plays with at least three close samples | 62 / 90 | 84 / 90 |
| Plays with at least three **consecutive** close samples | 60 / 90 | 84 / 90 |
| Mean closest arm distance | 0.47 yd | 0.29 yd |
| Secondary defender with hips below 0.75 yd at 0.25 s after the end | 0 | 38 |
| Short SF replay, measured separately | 0 / 7 | 7 / 7 |

**Six plays still fail the arm check.** In game 2022090800, review 2093 for a persistent gap, 3190, 3576 and 414 for separation before the recorded end, and 954 and 2884 for late contact. In 3576 the closest arm gap changes from roughly 0.25 yd half a second before the end to 3.28 yd at the end. A single down timestamp cannot tell us whether a defender tripped the runner, released early or lost the tackle. Forcing a permanent grip would make those plays worse.

**Two checks got worse.** Across the wider available window from 0.90 s before to 0.60 s after the finish, samples with head joints closer than 0.33 yd rose from one to two. Review plays 1991 and 2934. The largest horizontal hip step over 50 ms rose from 0.50 to 0.52 yd for the lead and from 0.59 to 0.61 yd for the runner. These are warning signs. Joint distances alone cannot prove that helmets intersect. In the rendered pile, hands can visibly pass into bodies.

## What still breaks the illusion

The order below reflects what a viewer can see, especially in slow motion or at eye level.

| Priority | Failure | Work needed | How to judge it |
|---|---|---|---|
| 1 | The replay can miss a hit or end a play on the wrong defender. | Tag each approach, first touch, secure wrap, slip, assist, ground contact and release. Record who did what to whom, at which frame, and whether a person confirmed it. | Label separate unseen runs, screens, sacks, misses, sideline exits and obscured piles. Count incorrect participants, false tackles, missed tackles and timing error separately. |
| 2 | Bodies still fall on cue. The runner can lose balance before the defender owns the contact. | Author paired moves with a planted foot, pad compression, weight transfer, loss of balance and release. Match entry speed, side, leverage and lead foot. Include ankle trips, stiff arms, broken tackles, drag and fall-forward finishes. | Watch the side and reverse angles without labels at 1× and ¼×. A viewer should be able to name who caused the fall and when. Check grip drift, ground penetration and the first frame of lost balance. |
| 3 | Hands, pads and helmets can occupy the same space. Helpers can land on unsupported air. | Use swept collision shapes for limbs and pads, persistent grips with reach limits and an order for loading and releasing weight. Let late arrivals brake, step around or brace. | Log penetration depth and duration, wrist slip, suspended bodies, unsupported stacks and launch spikes for every participant, including blockers nearby. |
| 4 | The player's view can enter a helmet. The subject's whole mesh is hidden. Eyes follow an estimated heading. | Keep the player's arms, gloves, chest and ball visible with a separate near-body rig. Sweep the camera against nearby pads. Separate gaze from torso rotation and only drive gaze from reliable observations. | Inspect catch, tuck, impact, ground and recovery from both participants. Reject views through a mesh, a missing carrying arm or a camera looking away from visible action. |
| 5 | Cuts, stops and blocks still share too much motion. A backpedal can blend into a slide. | Build a collection of planted starts, squat and read, crossover, sprint, hard plant, block fit, shed, jump and landing. Pick transitions using contact foot, support leg and speed. | Measure horizontal boot travel during the full stance, knee continuity, takeoff and landing order. Test the same move at several speeds and on both feet. |
| 6 | Possession can look glued on through contact. A receiver may appear certain of a ball hidden by pads. | Couple catch, transfer, tuck and brace to hand targets. Give a loose ball its own path. Keep observed, predicted and coach-assigned states distinct. | Step through catch and release from the sideline and player view. Check the ball against fingers, forearm, ribs and ground. Never infer a fumble from a missing detection. |
| 7 | After the hit, everyone settles too neatly. | Add independent recovery, help-up, separation and deceleration timing. Continue pursuing only while play evidence supports it. | Review the last second with the whole formation visible. Check for simultaneous freezes, standing through other players and synchronized get-ups. |

## Keep Unity and expand the motion pipeline

The SF replay has field positions at 10 Hz, estimated possession and some event times. Its procedural rig supplies 15 driven joints. Two people can have nearly identical field paths while one wraps the waist and the other bounces off a shoulder. Their eyes and fingers are outside that input. Changing engines would preserve the ambiguity.

One useful tennis comparison is the [Australian Open's explanation of its animated feed](https://ausopen.com/articles/news/australian-open-2025-redefining-experience-global-fans). It describes skeletal tracking as an input. We cannot assume the same capture setup in a single broadcast shot of 22 overlapping players. [EA's account of tackling in Madden NFL 25](https://www.ea.com/ea-studios/ea-sports/news/boom-tech-ea-sports-madden-nfl-25) also describes selecting follow-up motion from body position and momentum. Those are useful design references. The replay here uses original procedural motion.

**The next investment should be a small, paired animation library and better evidence.** Capture consenting performers together or author paired clips in a tool such as Blender. Mark the contact hand, plant, balance change, landing and release on each. Retarget both performers together. On film, estimate visible shoulders, hips, knees and wrists with confidence scores and preserve occlusions. Keep Unity responsible for fitting the pair to the track, local contact constraints, cameras and repeatable scrubbing. Compare that pipeline with this version on unseen clips before funding any engine migration.

Call the player camera a reconstructed view. The current input cannot establish where a player actually looked.
