# Tracking through a crowd and replaying contact

For reviewed tackles, group finishes and known camera failures, see the [Tackles 9 movement and POV audit](tackle-and-pov-audit.md). The measurements below cover an earlier version.

## SF at Seattle

The comparison used the same 290 source frames, the NFL field mapping
and the [eight marked frames](calibration/visibility/sf-fast-labels.json).
The Windows runs used an RTX 5060. [Pitch Replay](https://github.com/Sujar-Henry/pitch-replay)
was evaluated as a reference tracker on this American football clip. Its
result here says little about its intended soccer use.

| Windows tracking test | Player locations matched | Consistent links | Visible ball samples recovered |
|---|---:|---:|---:|
| Pitch Replay at ad04c016 | 113 / 123 | 28 / 34 | 7 / 19 |
| Hindsight before | 116 / 123 | 31 / 34 | 18 / 19 |
| Hindsight after | 120 / 123 | 34 / 34 | 19 / 19 |

A location match means a tracked box contains a marked torso point.
Links compare two sightings of the same person. A complete set of sampled
links leaves intermediate frames untested. The ball count covers a small
reviewed set of visible frames. It excludes estimated holds and hidden
travel. The Mac baseline already matched 120 locations and 34 links on
this development clip. These figures should be checked on independent
labels before making a general accuracy claim.

The production detector and weights are unchanged. A second association
pass checks unclaimed detections against later sightings, team colors,
camera edges and nearby players. When two opponents obscure a player,
the search requires both opponents to remain on opposite sides and
overlap the search area through the gap. Truncated lower legs can be
marked as an estimate even when the torso is visible.

The ball search can extend a smooth flight one frame earlier at a
player's silhouette. A candidate must be a unique compact component on
grass, absent in both camera-aligned neighbors. The fitted trajectory
defines the search area. Only an observed component supplies the point.

## How the replay handles bodies

[EA's discussion of leverage](https://www.ea.com/games/madden-nfl/madden-nfl-26/news/madden-26-gridiron-notes-gameplay-deep-dive)
and [its description of impact phases](https://www.ea.com/technology/news/boom-tech-ea-sports-madden-nfl-25)
informed the movement review. Hindsight uses its own constraints and
procedural animation. A replay must reproduce a measured outcome when
scrubbed in either direction.

1. ContactPath samples the play at least 30 times per second. Across a
   close pass it chooses a consistent side and shares the displacement
   by body size, facing, possession and observation confidence. A measured
   skeleton can step up to 0.38 yards from its marker. An estimated one
   can yield up to 0.98 yards. The upper body may also lean.
2. The gait uses the adjusted ground path for stride and foot placement.
   At high speed the free heel recovers relative to the hips. A grounded
   shoe still uses the world position of its plant.
3. After the pose and tackle have been sampled, AthleteContact separates
   the helmets, pads, chests and hips. The legs reach back to the planted
   boots. A free arm can bend around an opponent's pads. Gripping,
   throwing, receiving and wrapping take priority over this adjustment.

These are replay constraints. They do not change the raw track, award
a tackle, identify a winner or simulate a different play outcome.

## Matched contact checks

An offline check sampled the same stored plays before and after the
movement change. For each nearby pair at each instant it counted at
most one deep overlap if body spheres intersected by more than 0.06 yards
(2.16 inches). The spheres were centered on the helmet, chest, shoulder
joints and hips. Reference radii in yards were 0.18, 0.20, 0.148 per
shoulder and 0.184, scaled by 0.2 + 0.8 times the athlete's width scale.
Arm checks tested wrists and elbows against those spheres separately.
The count measures time spent overlapping. A long collision can contribute
many samples.

| Replay set | Sample rate | Body before | Body after | Arm before | Arm after |
|---|---:|---:|---:|---:|---:|
| 115 recorded plays | 20 Hz | 1,076 | 24 | 17,550 | 1,041 |
| SF excerpt | 60 Hz | 221 | 0 | 192 | 20 |
| Oregon excerpt | 60 Hz | 152 | 0 | 154 | 25 |

The check does not cover every triangle, finger, cleat, frame between
samples or camera angle. Piles and sudden tracking changes can still
produce clipping. The Unity checks in ReplayContactVerify exercise
crossing players at 10, 25 and 60 Hz, a distant bystander, an estimated
runner, fixed tracking coordinates and reverse seeking. VarsityVerify
also checks sprint recovery, ground contact and throwing mechanics.
