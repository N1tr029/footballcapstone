"""Render the controlled change-of-direction drill from TestCuts.cs on a fixed field."""
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

tools = Path(__file__).resolve().parent
sys.path.insert(0,str(tools))
from field_studio import setup_field, low_sun, turf_kick
from studio_motion import key_pose, pose, vector

studio = tools.parent / "Studio"
source = Path(tempfile.gettempdir()) / "HindsightMotion"
frames = json.loads((source / "Cut.json").read_text())
bpy.ops.wm.open_mainfile(filepath=str(studio/"Varsity.blend"))
scene = bpy.context.scene
rig = bpy.data.objects["Player"]
football = bpy.data.objects["Football"]
camera = scene.camera
for obj in list(scene.objects):
    if obj.type=="LIGHT" or obj.name=="Plane":
        bpy.data.objects.remove(obj,do_unlink=True)

setup_field(scene)
if "--baseline" not in sys.argv:
    low_sun(scene)
rig.animation_data_clear()
cloth=bpy.data.objects["Varsity"].data
cloth.shape_keys.animation_data_clear()
football.animation_data_clear()
football.hide_viewport=football.hide_render=False
scene.timeline_markers.clear()
scene.timeline_markers.new("Plant",frame=37)
scene.frame_end=len(frames)
scene.render.fps=24
# One moving root, the same field coordinates and orientation as the app.
runner=bpy.data.objects.new("Tracked center",None)
scene.collection.objects.link(runner)
for obj in [rig,bpy.data.objects["Varsity"],football]:
    obj.parent=runner

# The controlled left cut has an outside (right) plant at mid-clip.
# Release the turf at the final grounded toe, opposite the exit stride.
mid=len(frames)//2
def front_stud(frame):
    ankle,point=pose(frame)[11]
    return point+ankle @ Vector((0,.19,-.091))
lift=next(i for i in range(mid,len(frames)) if front_stud(frames[i]).z>.009)
last=frames[lift-1]
heading=Quaternion((0,0,1),-math.radians(last["angle"]))
toe=vector(last["origin"])+heading @ front_stud(last)
backward=(vector(last["origin"])-vector(frames[lift+3]["origin"])).normalized()
turf_kick(scene,toe,backward,lift,48)

camera.data.type="PERSP"
camera.data.lens=88
camera.data.dof.use_dof=True
camera.data.dof.aperture_fstop=1.86
camera.data.dof.aperture_blades=9
camera.data.dof.focus_distance=9.96
camera.data.clip_end=200
for i,record in enumerate(frames,1):
    origin=vector(record["origin"])
    runner.location=origin
    runner.rotation_euler.z=-math.radians(record["angle"])
    runner.keyframe_insert("location",frame=i)
    runner.keyframe_insert("rotation_euler",frame=i)
    football.location=vector(record["center"])
    football.rotation_quaternion=vector(record["axis"]).to_track_quat('Y','Z')
    football.keyframe_insert("location",frame=i)
    football.keyframe_insert("rotation_quaternion",frame=i)
    key_pose(rig,cloth,record,i)
    # Smooth only the camera's follow path. The cleats stay in world space.
    radius=min(i-1,len(frames)-i,5)
    nearby=frames[i-1-radius:i+radius]
    follow=sum((vector(r["origin"]) for r in nearby),Vector())/len(nearby)
    camera.location=follow+Vector((5.7,8.216,1.08))
    camera.rotation_euler=(Vector((-5.7,-8.216,-.13))).to_track_quat('-Z','Y').to_euler()
    camera.keyframe_insert("location",frame=i)

for obj in [rig,runner,camera,football]:
    for fcurve in obj.animation_data.action.fcurves:
        for key in fcurve.keyframe_points:
            key.interpolation="LINEAR"
scene.cycles.device="CPU"
scene.cycles.denoiser="OPENIMAGEDENOISE"
if "--gpu" in sys.argv:
    prefs=bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type="OPTIX"
    prefs.get_devices()
    if not any(device.type=="OPTIX" for device in prefs.devices):
        raise RuntimeError("OptiX device unavailable. Omit --gpu for CPU rendering.")
    for dev in prefs.devices:
        dev.use=dev.type=="OPTIX"
    scene.cycles.device="GPU"
    scene.cycles.denoiser="OPTIX"
scene.render.use_persistent_data=True
scene.render.resolution_x=1152
scene.render.resolution_y=720
scene.render.resolution_percentage=100
scene.cycles.samples=8
scene.cycles.max_bounces=3
scene.cycles.diffuse_bounces=2
scene.render.use_motion_blur=True
scene.render.motion_blur_shutter=.15
scene.render.filepath="//Cut/"
scene.frame_set(45)
scene.view_settings.exposure=.34
bpy.context.preferences.filepaths.save_version=0
if "--baseline" in sys.argv:
    scene.render.resolution_x=1600
    scene.render.resolution_y=1000
    scene.cycles.samples=72 if "--gpu" in sys.argv else 16
    scene.render.filepath=str(studio/"Daylight.png")
    bpy.ops.render.render(write_still=True)
elif "--detail" in sys.argv:
    # Crop with the lens. Preserve camera distance, perspective and exposure.
    scene.frame_set(8)
    camera.data.lens=162
    camera.rotation_euler=Vector((-5.7,-8.216,.32)).to_track_quat('-Z','Y').to_euler()
    camera.data.dof.focus_distance=9.7
    camera.data.dof.aperture_fstop=3.8
    scene.render.resolution_x=1600
    scene.render.resolution_y=1000
    scene.cycles.samples=96 if "--gpu" in sys.argv else 24
    scene.render.filepath=str(studio/"Detail.png")
    bpy.ops.render.render(write_still=True)
elif "--inspect" in sys.argv:
    scene.render.resolution_percentage=75
    scene.cycles.samples=5
    for i in [37,8,45,64]:
        scene.frame_set(i)
        scene.render.filepath=str(source/f"cut-study-{i}.png")
        bpy.ops.render.render(write_still=True)
else:
    bpy.ops.wm.save_as_mainfile(filepath=str(studio/"Cut.blend"),compress=True)
    scene.cycles.samples=72 if "--gpu" in sys.argv else 16
    scene.render.resolution_x=1600
    scene.render.resolution_y=1000
    scene.render.filepath=str(studio/"Cut.png")
    bpy.ops.render.render(write_still=True)
    if "--video" in sys.argv:
        import imageio_ffmpeg
        scene.cycles.samples=32 if "--gpu" in sys.argv else 7
        scene.render.resolution_x=1728 if "--gpu" in sys.argv else 1152
        scene.render.resolution_y=1080 if "--gpu" in sys.argv else 720
        scene.render.filepath=str(source/"cut_")
        bpy.ops.render.render(animation=True)
        subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),"-loglevel","error","-y",
            "-framerate","24","-i",str(source/"cut_%04d.png"),"-frames:v",str(len(frames)),
            "-an","-c:v","libx264","-crf","15","-pix_fmt","yuv420p",
            "-movflags","+faststart",str(studio/"Cut.mp4")],check=True)
