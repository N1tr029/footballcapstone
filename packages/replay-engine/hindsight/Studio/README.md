# Varsity player asset

Start the [local workspace](../../../../README.md#try-hindsight) and open
[Player studio](http://127.0.0.1:8765/studio/Player.html) to inspect the
original athlete in WebGL 2. Drag to orbit, pinch or scroll to zoom, and
select **Plant** then **Footwork** to study the right shoe. Change the
light or jersey without advancing the clock. With keyboard focus on the
model, use arrows to rotate, plus and minus to zoom, and space to play.

Without a server, open [the lighting comparison](Compare.html), [the cut video](Cut.mp4) or [the research notes](Realism.md). Keep the images and MP4 beside the comparison page.

The [regeneration steps](#regeneration) create two Blender files locally. Open `Cut.blend` to inspect the 59° left cut. The 72 frames are sampled at 48 Hz and displayed at 24 fps. Frame 37 marks the outside plant. The heel rises on frame 40 and the front studs stay down through frame 41. The lighting comparison uses frame 45. The stadium backdrop and detailed grass are composed for this camera path.

Open `Varsity.blend` in Blender 4.3 or later. Frames 1–48 show two slow-motion running cycles carrying the football. Frames 49–51 hold separate sprint, throwing and center poses. The blue and gold number 15 uniform is a studio example. Unity supplies each player's colors and number. Studio lighting and shaders differ from Unity.

## Unity

Open the parent project in Unity 6000.6.3f1 and choose **Hindsight → Validate player assets**. The editor check loads the jersey atlas and shaders, loads two tracked plays in a temporary preview scene, then checks the ball and bakes every skinned mesh at six sample times per play. In Play mode the old cylinder and facing marker are hidden when the player is prepared. The existing overhead label stays available.

The generated mesh has 30,082 vertices and 57,634 triangles. It uses 15 solved joints and six additional pivots for the knees, shoulder pads and elbows, in yards with +Z forward. Three jersey shapes respond to flexion and twist. A single skinned renderer contains the uniform and equipment. The model includes a V-neck, shaped pads, a visor gasket, chin straps, molded cleat plates and individual studs. A transparent mesh adds local contact shading. The sample scene uses a 21° directional light and the turf receives player shadows. Strong cuts can trigger short-lived grass fragments timed in play seconds.

## Movement assumptions

The solver precomputes a damped response to acceleration. The helmet turns into a change of heading up to 0.145 seconds ahead of the feet. The free arm balances the turn. During push-off, the shoe rotates around the front studs. The last grounded toe position sets the origin for the grass fragments. These are procedural estimates of body mechanics. The camera tracks alone cannot tell us which foot planted.

Tracking determines the root position and yaw. The solver estimates cadence, ankle anchors, bends, lean and arm movement. It limits abrupt changes only in its internal stride reference. Player proximity drives a damped pressure response. Ball proximity and event timing cue hand gestures. These are visual estimates. Four projection passes separate approximate helmet, chest, shoulder and hip volumes. The rig bends its knees to maintain planted feet and aims free hands toward an opponent's pads. Body displacement is capped at 0.235 yards horizontally per player. Intersections can remain, especially in piles or when the underlying tracks cross. The solver does not simulate tackles or change recorded outcomes. Hands can miss the tracked ball. Both the build and skin tones are generic, with wider proportions for linemen.

## Checks on the bundled plays

The standalone runs covered 122 plays, 804,936 player poses, 13,136 possession samples and 52 controlled cuts. Across the tested cut the planted boot stayed within 0.01 yards of its starting point. In the Blender drill the camera kept the entire player and ball in frame. These checks cover the asset files and solver. Unity import, image quality and frame time still need to be checked in the editor.

The grip estimator held the ball on 46 of 50 completed passes and kept it free on all 12 incompletions after release. On plays 56, 1334, 1427 and 3513 the nearest tracked offensive player stayed over 1.22 yards from the ball after the catch event. In these cases the visible ball follows its recorded field position.

## Regeneration

From the Unity project root, run the following in a Visual Studio Developer PowerShell with a modern Roslyn C# compiler and .NET Framework references.

```powershell
$files = 'PlayTimeline','ThrowArc','AthleteMotion','AthleteTrack','AthleteContact' | ForEach-Object { "Assets/Scripts/Playback/$_.cs" }
foreach ($test in 'TestMotion','TestPossession','TestCuts') {
    $sources = @('tools/TestMotion.cs','Assets/Scripts/Data/PlayData.cs') + $files
    if ($test -ne 'TestMotion') { $sources += "tools/$test.cs" }
    csc /optimize+ "/main:$test" "/out:$env:TEMP\$test.exe" /r:System.Numerics.dll /r:System.Web.Extensions.dll $sources
    if ($LASTEXITCODE) { throw "Compilation failed for $test" }
    & "$env:TEMP\$test.exe"
    if ($LASTEXITCODE) { throw "Checks failed for $test" }
}
```

The tests run the project's solver, timeline and cue logic using small replacements for Unity scalar and vector math. They check joint validity, leg lengths, contact overlap, planted foot displacement, possession cues, backpedaling, shuffling, braking, toe release and seek repeatability. They also export poses to the HindsightMotion folder in the system temporary directory.

To rebuild the runtime mesh and number atlas, use a Python 3.11 environment with bpy 4.3.0, numpy 1.26.4 and Pillow. For the MP4 install imageio-ffmpeg as well.

```powershell
python tools/build_athlete.py
python tools/build_athlete.py --preview --block
python tools/build_athlete.py --preview --stride
python tools/check_athlete.py
python tools/render_cut.py --baseline
python tools/render_cut.py --detail
python tools/render_cut.py --video
python tools/check_cut.py
```

The preview commands regenerate the studio files from the test output. Append `--gpu` to each render command on an OptiX system for the sample counts and resolution used here. The CPU presets use fewer samples and a smaller video. In Blender, switch the Cycles device and denoiser to CPU and OpenImageDenoise on systems without OptiX.

For the live 3D view, run `python tools/export_cut.py` after TestCuts and
`python tools/render_bowl.py --gpu` to render the two stadium panoramas.
The former writes Cut.bin with 72 poses, 21 skin transforms per pose and
one rigid football transform. The browser reads the mesh, leather, three
jersey shapes and number atlas directly from the runtime resources. It
renders the athlete, shadow map, turf and airborne clippings in WebGL.
Only the distant stands use the panoramic background. The panoramas also
supply the helmet and visor reflections. The browser and Unity have
separate shaders, cameras and render pipelines.

Block.png shows the two selected linemen in a studio kit. The isolated carry uses a controlled 8 yd/s input sampled over 0.855 seconds and displayed over two seconds. The generator is the source for the runtime mesh. Changes made in the Blender file alone stay in the studio version.

## Pursuit drill and demo

[Scrimmage.mp4](Scrimmage.mp4) is the 11-on-11 upload test. In **Film analysis** choose **Try 11 vs 11**. It sends the same multipart video field as an uploaded file, with no landmarks or roster. The detector matched 409 of 440 possible positions to distinct people across 20 samples and verified both groups of eleven in four samples. We used this clip to tune the detector. These figures describe that fixture only.

To regenerate the reference positions, run the following in the Unity project root. The render writes the evaluation-only landmarks to the system temporary directory. Both bundled tracking movies are fixed test fixtures. Rebuilding them with a newer mesh or solver can change detection results.

```powershell
csc /optimize+ "/out:$env:TEMP\Scrimmage.exe" /r:System.Numerics.dll /r:System.Web.Extensions.dll tools/Scrimmage.cs Assets/Scripts/Playback/AthleteMotion.cs
if ($LASTEXITCODE) { throw "Scrimmage compilation failed" }
& "$env:TEMP\Scrimmage.exe"
python tools/render_drill.py --gpu --scrimmage
```

[Drill.mp4](Drill.mp4) contains six original runners in one continuous two-second shot.
The detector receives the clip and [four field landmarks](Calibration.json).
The solver writes the reference positions to a separate file for testing.
From the Unity project root, use the same C# and Blender environments as above.

```powershell
csc /optimize+ "/out:$env:TEMP\Drill.exe" /r:System.Numerics.dll /r:System.Web.Extensions.dll tools/Drill.cs Assets/Scripts/Playback/AthleteMotion.cs
if ($LASTEXITCODE) { throw "Drill compilation failed" }
& "$env:TEMP\Drill.exe"
python tools/render_drill.py --gpu
```

For an accuracy check against the bundled video, only the C# step is needed.
After running the [workspace launcher](../../../../scripts/start-hindsight.ps1),
run these commands at the repository root in another PowerShell window.

```powershell
$env:HINDSIGHT_DRILL_TRUTH = "$env:TEMP\HindsightMotion\Drill.json"
$env:HINDSIGHT_YOLOX_MODEL = "$env:LOCALAPPDATA\Hindsight\object_detection_yolox_2022nov.onnx"
& "$env:LOCALAPPDATA\Hindsight\api-venv\Scripts\python.exe" -m pytest -s apps/api/tests/test_video.py::test_drill_accuracy
& "$env:LOCALAPPDATA\Hindsight\api-venv\Scripts\python.exe" -m pytest -s apps/api/tests/test_motion_projection.py::test_forecast_from_trimmed_video
```

The test matches each identity once at the first sample and checks for
swaps thereafter. Across 120 synthetic positions the median error was
0.161 yards and the 95th percentile was 0.286 yards. All six tracks kept
their identities. Real video can have occlusions, changing camera angles
and calibration errors absent from this drill.

[Movement.png](Movement.png) is a direct field export for track 2. To
reproduce it, analyze the built-in sample, select track 2 and choose
**Save diagram**. The dashed extension uses the [anonymous motion
model](../../../counterfactual/MOTION.md). The full clip supports projections
for three tracks. A separate test submits only the first 33 frames, then
compares the six available half-second projections against withheld
synthetic positions. The median error on those six endpoints was 0.32 yards.
Those tests measure different aspects of this specific drill.

[Hindsight.mp4](Hindsight.mp4) is a silent 24-second 4:5 demo. The opening
cut and 11-on-11 scrimmage are Blender renders. The orbit and footwork
shots use the live WebGL viewer. The visible counts, relative field
coordinates and closest gap come from the automatic video endpoint.
The separate pass chart uses a recorded game included in model training.
To regenerate the demo, start the workspace and run
`node scripts/make-demo.cjs` from the repository root with Playwright,
Chrome and FFmpeg installed. Use `--inspect` to preview one JPEG for each
shot in the system temporary directory. The script supports
`HINDSIGHT_URL`, `PLAYWRIGHT_PATH` and `FFMPEG` overrides.
