# Varsity player and movement reference

This branch contains the original Hindsight player, football, turf and motion solver for the Windows reference scene. The browser preview uses the same mesh data and a 72-frame cut sampled at 48 Hz. To inspect it, run the following from `packages/replay-engine/hindsight` in a clean checkout.

```sh
python3 -m http.server 8766 --bind 127.0.0.1
```

Open [Player studio](http://127.0.0.1:8766/Studio/Player.html) in a WebGL 2 browser. Choose **Plant** and **Footwork**. The right boot holds through frames 35–39, the heel rises on frame 40 and the front studs release after frame 41. Switch between daylight and low sun while paused. Drag to orbit, pinch or scroll to zoom, or focus the model and use the arrow keys. The preview needs the sibling `Assets/Resources/Hindsight` directory. The application server and video footage are optional.

## Athlete detail

The interactive player and the Blender still use the same revised silhouette. The open helmet shows a modeled brow, eyelids, eyes, nose, lips and cheek pads. A curved cage and chin cup follow the helmet pivot. The shoulder shells have distinct top and lower edges, the chest panels ride over the pads, and the inseams and side panels follow the jersey folds. The knee insert and sock share an anchor at the hem. Curl, glove inserts and knuckle seams are modeled on each finger. Fingers currently move with the hand, and the face uses a single fixed expression.

On a compatible desktop build (15e7dbd or later), start the app with `-hindsightAthlete` followed by the absolute path to the `Assets/Resources/Hindsight` directory here. Keep Varsity.bytes and Folds.bytes together. Omit the option to use the bundled model. Both versions use the same 21 joints. The updated model has 10,744 deltas per jersey shape. WebGL lighting and material changes only affect Player studio.

## Unity integration

The reference project uses Unity 6000.6.3f1 and URP 17.6.0. Commit `8482844` adds the source assets, shaders, scripts and checks to the Windows baseline at `ac78452`. Commit `2fca1cf` demonstrates how to attach them to that version of the scene. When integrating with the desktop app at `d4d509f`, keep its scene, player and ball prefabs, camera and playback APIs.

1. Copy the Hindsight resources with their Unity metadata. Keep existing folder metadata if the destination folder already exists. Import AthleteSkin, AthleteMotion, AthleteTrack, AthleteContact and CleatSpray with their metadata. Adapt the view bindings and validation script to the destination prefabs.
2. Create Varsity under the unscaled player root. Disable the previous animated Model subtree and its helmet setup. Retain labels, player visibility and the eye and ball anchors. Use team colors and hide the number when identity is unknown. Apply visibility changes to the skin, contact shade and new grass particles.
3. Once per play time, sample all visible players, resolve contacts, then apply each solved pose. Skip unobserved or hidden players in pressure and contact calculations. Preserve the desktop timeline's carrier, throw, snap, multi-event and fall handling. Use the original tracking positions and heading for the root.
4. Attach the Leather ball at the unscaled ball root and disable its previous model. Preserve carried and free-ball visibility and rotation. The reference scene uses a ball center height of 0.097 yd on the ground.
5. The sample sun uses elevation 21.05 degrees, yaw 105.82 degrees, intensity 3.2 and temperature 4240 K. If the field already tints alternating five-yard strips, set `_Mown` to zero to avoid applying the effect twice. Compare low-sun shadows, visor reflections, jersey numbers and foot contact in both views. WebGL and URP use separate shaders.

## Rig and resource formats

Use yards, +Y up and +Z forward. Solved pivots and quaternions (x, y, z, w) are absolute in the local space of the player. All bones share a parent. Apply root heading once. Linemen use a model scale of (1.165, 1, 1.13).

| Indices | Order |
| --- | --- |
| 0–2 | Pelvis, torso, helmet |
| 3–8 | Left thigh, shin, boot, upper arm, forearm, glove |
| 9–14 | Right thigh, shin, boot, upper arm, forearm, glove |
| 15–17 and 18–20 | Left and right kneecap, shoulder pad, elbow |

Each helper sits at the child's pivot. Interpolate thigh to shin at 0.5, torso to upper arm at 0.35 and upper arm to forearm at 0.5 using quaternion slerp. See `AthleteSkin.cs` for the bind pose and shader attributes.

| Resource | Contract |
| --- | --- |
| Varsity.bytes | HSA2, 21 pivots, 50,139 vertices, 93,994 triangles, two weights per vertex. Preserve vertex order, rest positions in TEXCOORD2 and the material palette. |
| Folds.bytes | HSF1, vertex-aligned jersey deltas for left gather, right gather and compression. |
| Leather.bytes | HSB1, rigid football. |
| Digits.png | Jersey number atlas shared with the browser. |
| Cut.bin | HSP1, 72 frames at 48 Hz, 376 floats per frame including 21 skin transforms and one ball transform. See `tools/export_cut.py`. |
| Afternoon.jpg and Sunset.jpg | Rendered stadium backgrounds and reflection sources for WebGL. |

## What the motion checks cover

The solver estimates gait, plant timing, lean and hand placement from tracks. Projection passes separate approximate body volumes while preserving foot anchors. Piles can still intersect and hands can miss the ball. These poses cannot establish which foot touched the ground in real footage.

The Windows standalone tests cover 52 controlled cuts, 122 plays, 804,936 player poses and 13,136 possession samples. The grip estimate attached the ball on 46 of 50 completions and kept it free on all 12 incompletions. Check imported prefabs, visibility, skinning, lighting and frame time inside Unity separately. The editor validation command is **Hindsight → Validate player assets** on the reference scene.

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

To rebuild the runtime mesh and number atlas, use a Python 3.11 environment with bpy 4.3.0, numpy 1.26.4 and Pillow. Install imageio-ffmpeg for optional video renders. Use a disposable checkout for regeneration because these commands write asset files.

```powershell
python tools/build_athlete.py
python tools/build_athlete.py --preview --asset-only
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
