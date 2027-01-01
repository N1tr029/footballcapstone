# What makes the player look grounded?

Open the [lighting comparison](Compare.html) and [half-speed cut](Cut.mp4). Both use the same original Hindsight player and the same controlled drill. They were rendered in Blender. Unity uses the exported geometry and motion solver with its own lighting and materials.

**The first thing to judge is the planted foot.** Pause at 1.50 seconds. The torso is already turning left while the outside cleat holds a patch of turf. The shoe, hip and shadow give three independent cues that the player has weight. A brighter helmet would do little to fix a sliding foot.

## What to look for

| Priority | What the reference tells us | What to inspect in Hindsight |
|---|---|---|
| 1. Body shape and equipment fit | EA describes mapping athlete scan data to a rebuilt skeleton in [Madden 24’s SAPIEN breakdown](https://www.ea.com/playtesting/news/madden-24-gameplay). | Compare the [runner](Carry.png) and [linemen](Block.png). The pads should stay broad as the elbows bend. Six helper pivots preserve knee, pad and elbow shapes. The two builds share a generic body and an opaque visor. |
| 2. Weight transfer | [Madden 26’s movement notes](https://www.ea.com/games/madden-nfl/madden-nfl-26/news/madden-26-gridiron-notes-gameplay-deep-dive) treat changes of speed and direction separately. A [biomechanics review by Dos’Santos and colleagues](https://pmc.ncbi.nlm.nih.gov/articles/PMC6132493/) relates approach speed and turn angle to braking, foot placement and trunk lean. | Scrub frames 35–41 of [the cut](Cut.blend). The hips lower, the right foot plants wide, the torso leans toward the exit and the heel rises. The synthetic course slows from 7.75 to 4.05 yd/s. Joint poses and ground forces were not measured. |
| 3. Fabric over pads | EA calls out animated wrinkles, jersey twist and equipment fit in [Madden 26’s presentation notes](https://careers.ea.com/games/madden-nfl/madden-nfl-26/news/madden-26-gridiron-notes-presentation-deep-dive). | Compare the waist on the [throwing pose](Pass.png) and [carry](Carry.png). Two opposing folds respond to torso twist and another compresses the front during flexion. These three authored deformations approximate cloth and cost less than simulating a garment for every player. |
| 4. Surface response | The [Frostbite shading course](https://media.contentapi.ea.com/content/dam/eacom/frostbite/files/course-notes-moving-frostbite-to-pbr-v2.pdf#page=13) describes roughness and how materials handle light. | In the [close-up](Detail.png), look for a sharp reflection across the visor, a wider highlight on the shell, soft cloth and grain on the ball. The Unity shader uses bind coordinates so the knit stays attached to the moving jersey. Fine detail fades when it becomes smaller than a pixel. |
| 5. Field and sky | EA explains bounced stadium light in [College Football 25](https://www.ea.com/news/gibs-lighting-ea-sports-college-football-25). That article documents a different game. | Drag across [frame 45](Compare.html). A 21° side light and cool sky separate the glove from the ball and lengthen the cast shadow. The 35.5° setup is brighter across the chest. Elevation, direction, light color, intensity and sky change together. Both tests hold lens, exposure, pose and material settings fixed. |

## What the field test revealed

Pointing a low sun directly toward the camera made the turf look beige. Moving it to the side and reducing grass reflections kept green in the highlights. The Unity material blends broad color shifts, tufts and finer blades in field coordinates, with softer variation in the painted lines. The analytics overlays retain their own colors.

The camera sits 1.08 yards above the field. An 88 mm lens keeps the full player and planted cleat visible. The camera follows a smoothed path while the feet and loose grass stay in field space. The Blender shot uses a detailed grass patch, two sections of stands, stadium lamps and 74 loose fragments. Unity uses filtered turf and a smaller 48-fragment effect on strong cuts. The timing comes from the cleat leaving the ground. The fragment count, launch speeds and camera settings are art choices.

## Remaining work in order of impact

1. **Compare a Unity capture at the same distance.** Check the face mask in shadow, the white uniform in sun, the field markings overhead and the camera inside the helmet. Profile all 22 players on the target hardware before adding geometric detail. The app does not include the Blender crowd or its path-traced reflections.
2. **Vary the bodies.** Author distinct shoulder widths, leg lengths, pad fits and hand shapes for different positions. The current wider lineman shares the runner’s skeleton. Faces and individually articulated fingers would improve tight shots.
3. **Validate against measured motion.** Compare the timing of hip drop, foot contact and hand placement with synchronized multi-angle footage. The current tests check geometry and repeatability. They cannot establish whether the estimated limbs match a particular athlete.
