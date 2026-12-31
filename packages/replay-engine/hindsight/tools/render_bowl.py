"""Render the original stadium in a 360° strip for the live player camera.

The strip spans -10 to +35 degrees elevation. The WebGL field and its
shadows replace the foreground. The high sky is extended analytically.
"""
from math import pi, radians
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from field_studio import setup_field, low_sun

out = Path(__file__).resolve().parents[1] / "Studio"
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "CYCLES"
setup_field(scene)
stand = bpy.data.objects["Sideline and stands"]
stand.location.y = 12
bpy.data.objects["Home stands"].location.y = -12
for i in (-1, 1):
    bank = stand.copy()
    bank.rotation_euler.z = -i*pi/2
    bank.location = (i * 13, i * 36, 0)
    scene.collection.objects.link(bank)
    light = bpy.data.objects["End zone lights"].copy()
    light.location.z = -3.2
    light.rotation_euler.z = pi if i == -1 else 0
    light.location.y = i*4
    scene.collection.objects.link(light)
bpy.data.objects.remove(bpy.data.objects["End zone lights"], do_unlink=True)

camera = bpy.data.cameras.new("Hash camera")
camera.type = "PANO"
camera.panorama_type = "EQUIRECTANGULAR"
camera.latitude_min, camera.latitude_max = radians(-10), radians(35)
scene.camera = bpy.data.objects.new("Center field", camera)
scene.collection.objects.link(scene.camera)
scene.camera.location = (0, 0, 1.15)
scene.camera.rotation_euler = (pi / 2, 0, 0)
scene.cycles.samples = 16
scene.cycles.max_bounces = 3
scene.cycles.diffuse_bounces = 2
scene.cycles.use_denoising = True
if "--gpu" in sys.argv:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "OPTIX"
    prefs.get_devices()
    for dev in prefs.devices:
        dev.use = dev.type == "OPTIX"
    scene.cycles.device = "GPU"
    scene.cycles.denoiser = "OPTIX"
scene.render.resolution_x = 7680
scene.render.resolution_y = 960
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "JPEG"
scene.render.image_settings.quality = 96
scene.view_settings.exposure = .34
for name in ("Afternoon", "Sunset"):
    if name == "Sunset":
        low_sun(scene)
    scene.render.filepath = str(out / (name + ".jpg"))
    bpy.ops.render.render(write_still=True)
