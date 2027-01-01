"""Render an original fixed-camera pursuit drill for the video analysis path.

Run Drill.cs first. Only the movie and first-frame field landmarks go to
the detector. The solver's centers stay in the temporary directory for QA.
"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
from PIL import Image

tools = Path(__file__).resolve().parent
sys.path.insert(0, str(tools))
from studio_motion import key_pose, vector
from field_studio import setup_field

studio = tools.parent / "Studio"
source = Path(tempfile.gettempdir()) / "HindsightMotion"
wide = "--scrimmage" in sys.argv
name = "Scrimmage" if wide else "Drill"
players = json.loads((source / (name + ".json")).read_text())
bpy.ops.wm.open_mainfile(filepath=str(studio / "Varsity.blend"))
scene = bpy.context.scene
base = bpy.data.objects["Varsity"]
rig = bpy.data.objects["Player"]
ball = bpy.data.objects["Football"]
camera = scene.camera
for obj in list(scene.objects):
    if obj.type == "LIGHT" or obj.name == "Plane":
        bpy.data.objects.remove(obj, do_unlink=True)
rig.animation_data_clear()
base.data.shape_keys.animation_data_clear()
base.hide_render = True
ball.animation_data_clear()
ball.hide_render = ball.hide_viewport = False
scene.timeline_markers.clear()
scene.frame_end = len(players[0]["frames"])
scene.render.fps = 24
setup_field(scene, wide=True)
camera.data.type = "PERSP"
camera.data.lens = 46
camera.data.dof.use_dof = False
camera.location = (23, -2.2, 13)
if wide:
    camera.location = (47, -11, 29)
    camera.data.lens = 49
camera.rotation_euler = (Vector((0,0,.84))-camera.location).to_track_quat('-Z','Y').to_euler()
scene.render.resolution_x, scene.render.resolution_y = 1280, 720
if wide:
    camera.rotation_euler = (Vector((4.8,0,.84))-camera.location).to_track_quat('-Z','Y').to_euler()
    scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
scene.render.resolution_percentage = 100
scene.render.use_motion_blur = True
scene.render.motion_blur_shutter = .21
scene.view_settings.exposure = .12
scene.cycles.samples = 16
scene.cycles.max_bounces = 3
scene.cycles.diffuse_bounces = 2
scene.cycles.device = "CPU"
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.render.use_persistent_data = True
if "--gpu" in sys.argv:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    if not any(d.type == "OPTIX" for d in prefs.devices):
        raise RuntimeError("No OptiX device. Omit --gpu to use the CPU.")
    for device in prefs.devices:
        device.use = device.type == "OPTIX"
    scene.cycles.device, scene.cycles.denoiser = "GPU", "OPTIX"

atlas = Image.open(tools.parent / "Assets/Resources/Hindsight/Digits.png")
for k, player in enumerate(players):
    number = str(player["number"])
    root = bpy.data.objects.new("Runner "+number, None)
    if player.get("line"):
        root.scale = (1.165,1.13,1)
    arm = rig.copy()
    body = base.copy()
    body.data = base.data.copy()
    body.hide_render = False
    body.modifiers["Skin"].object = arm
    arm.parent = body.parent = root
    for item in [root,arm,body]:
        scene.collection.objects.link(item)
    if k == 0:
        ball.parent = root
    slots = body.data.materials
    jersey = slots[0].copy()
    slots[0] = jersey
    nodes = jersey.node_tree.nodes
    image = Image.new("RGB",(256,192))
    for i, digit in enumerate(number):
        col = 128*int(digit)
        image.paste(atlas.crop((col,0,col+128,192)),(128*i,0))
    path = source/f"drill_{number}.png"
    image.save(path)
    nodes["Image Texture"].image = bpy.data.images.load(str(path),check_existing=False)
    if player["away"]:
        ink = next(n for n in nodes if n.type=="MIX_RGB" and n.blend_type=="MIX")
        ink.inputs[1].default_value = (.89,.92,.98,1)
        ink.inputs[2].default_value = (.30,.008,.02,1)
        slots[1] = slots[1].copy()
        slots[1].node_tree.nodes["Principled BSDF"].inputs[0].default_value = (.39,.012,.023,1)
        slots[5] = slots[5].copy()
        slots[5].node_tree.nodes["Principled BSDF"].inputs[0].default_value = (.41,.014,.024,1)
    slots[4] = slots[4].copy()
    skin = next(n for n in slots[4].node_tree.nodes if n.type=="MIX_RGB")
    for shader_input in (skin.inputs[1],skin.inputs[2]):
        gain = (1,.53,2.12,.62,1.7,1.09)[k % 6]
        shader_input.default_value = (*[c*gain for c in shader_input.default_value[:3]],1)
    for frame, record in enumerate(player["frames"],1):
        root.location = vector(record["origin"])
        root.rotation_euler.z = -record["angle"]
        root.keyframe_insert("location",frame=frame)
        root.keyframe_insert("rotation_euler",frame=frame)
        key_pose(arm,body.data,record,frame)
        if k == 0:
            ball.location = vector(record["center"])
            ball.rotation_quaternion = vector(record["axis"]).to_track_quat("Y","Z")
            ball.keyframe_insert("location",frame=frame)
            ball.keyframe_insert("rotation_quaternion",frame=frame)

scene.frame_set(1)
# Field paint starts at Y=.85 downfield and X=-23.1 across. Landmarks
# lie on two five-yard lines and the inner edges of the NFL hash rows.
points = []
for x in [55,65]:
    for y in [70.75/3, (160-70.75)/3]:
        point = Vector((y-23.1,x-59.15,0))
        p = world_to_camera_view(scene,camera,point)
        assert 0<p.x<1 and 0<p.y<1
        points.append(dict(u=p.x,v=1-p.y,x=x,y=y))
if "--inspect" in sys.argv:
    scene.cycles.samples = 5
    for frame in [1,24,48]:
        scene.frame_set(frame)
        scene.render.filepath = str(source/f"{name.lower()}-study-{frame}.png")
        bpy.ops.render.render(write_still=True)
else:
    import imageio_ffmpeg
    scene.render.filepath = str(source/(name+"_"))
    bpy.ops.render.render(animation=True)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-y",
        "-framerate","24","-i",str(source/(name+"_%04d.png")),"-frames:v",str(scene.frame_end),
        "-an","-c:v","libx264","-crf","15","-pix_fmt","yuv420p",
        "-movflags","+faststart",str(studio/(name+".mp4"))],check=True)
    calibration = dict(points=points,level="nfl",propagate=False,snap_frame=0)
    target = source/"Scrimmage-field.json" if wide else studio/"Calibration.json"
    target.write_text(json.dumps(calibration,indent=2)+"\n")
