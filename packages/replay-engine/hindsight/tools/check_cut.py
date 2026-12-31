"""Check the saved cut drill in world and camera space without rendering."""
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion, Vector

tools = Path(__file__).resolve().parent
sys.path.insert(0, str(tools))
from jersey import fold_weights

records = json.loads((Path(tempfile.gettempdir()) / "HindsightMotion/Cut.json").read_text())
bpy.ops.wm.open_mainfile(filepath=str(tools.parent / "Studio/Cut.blend"))
scene = bpy.context.scene
assert (scene.frame_start, scene.frame_end, len(records)) == (1, 72, 72)
assert scene.render.fps / scene.render.fps_base == 24
assert scene.timeline_markers["Plant"].frame == 37
release = scene.timeline_markers["Push off"].frame
player = scene.objects["Varsity"]
rig = scene.objects["Player"]
ball = scene.objects["Football"]
flecks = [o for o in scene.objects if o.name.split(".")[0] in {"Clipping", "Soil"}]
assert len(flecks) == 74
shoe = player.vertex_groups["shoe1"].index
# Test actual planted studs as well as the two skeletal landmarks. Only
# vertices rigidly bound to the cleat count, excluding the elastic sock.
studs = [v.index for v in player.data.vertices if v.co.z < .01 and
         any(g.group == shoe and g.weight > .999 for g in v.groups)]
assert len(studs) >= 8
resolution = np.array([scene.render.resolution_x, scene.render.resolution_y])
assert scene.render.pixel_aspect_x == scene.render.pixel_aspect_y == 1


def vector(p):
    return Vector((p["X"], p["Z"], p["Y"]))


def world_vertices(obj, graph):
    evaluated = obj.evaluated_get(graph)
    verts = evaluated.data.vertices
    points = np.empty((len(verts), 4), dtype=np.float64)
    coords = np.empty(len(verts) * 3, dtype=np.float32)
    verts.foreach_get("co", coords)
    points[:, :3] = coords.reshape(-1, 3)
    points[:, 3] = 1
    return points @ np.asarray(evaluated.matrix_world).T


def check_camera(graph, frame, points):
    camera = scene.camera.evaluated_get(graph)
    projection = camera.calc_matrix_camera(graph, x=int(resolution[0]), y=int(resolution[1]))
    clip = points @ np.asarray(projection @ camera.matrix_world.inverted()).T
    assert np.isfinite(clip).all() and (clip[:, 3] > 0).all(), f"Behind camera at {frame}"
    ndc = clip[:, :3] / clip[:, 3:4]
    assert np.abs(ndc).max() < 1, f"Cut off at frame {frame}"
    pixels = (ndc[:, :2] + 1) * resolution * .5
    lo, hi = pixels.min(axis=0), pixels.max(axis=0)
    return np.r_[lo, resolution - hi], (hi[1] - lo[1]) / resolution[1]


def check_pose(record, frame):
    # Reconstruct the field transform independently from the JSON, including
    # the change of handedness from Unity's Y-up to Blender's Z-up axes.
    root = vector(record["origin"])
    heading = Quaternion((0, 0, 1), -math.radians(record["angle"]))
    expected = []
    for joint in record["pose"]:
        q = joint["Rotation"]
        rotation = Quaternion((q["W"], -q["X"], -q["Z"], -q["Y"]))
        expected.append((rotation, vector(joint["Point"])))
    assert len(expected) == 15
    for base in (3, 9):
        for a, b, fraction in ((base, base+1, .5), (1, base+3, .35), (base+3, base+4, .5)):
            expected.append((expected[a][0].slerp(expected[b][0], fraction), expected[b][1]))
    for (rotation, point), bone in zip(expected, rig.pose.bones, strict=True):
        matrix = rig.matrix_world @ bone.matrix
        label = f"Frame {frame}, {bone.name}"
        np.testing.assert_allclose(matrix.translation[:], (root + heading @ point)[:], atol=1e-5, err_msg=label)
        np.testing.assert_allclose(np.asarray(matrix.to_3x3()), np.asarray((heading @ rotation).to_matrix()),
                                   atol=1e-5, err_msg=label)
    keys = list(player.data.shape_keys.key_blocks)[1:]
    np.testing.assert_allclose([k.value for k in keys], fold_weights(expected[0][0], expected[1][0]),
                               atol=1e-5, err_msg=f"Jersey activation at {frame}")
    assert not ball.hide_render and not player.hide_render
    error = (ball.matrix_world.translation - root - heading @ vector(record["center"])).length
    axis_error = (ball.matrix_world.to_3x3().col[1] - heading @ vector(record["axis"])).length
    assert max(error, axis_error) < 1e-5, f"Ball drift at frame {frame}"
    return error, axis_error


margins, heights, feet, trajectory, scales, ball_errors = [], [], [], [], [], []
for frame, record in enumerate(records, 1):
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    ball_errors.append(check_pose(record, frame))
    posed = world_vertices(player, graph)
    all_points = np.vstack((posed, world_vertices(ball, graph)))
    margin, height = check_camera(graph, frame, all_points)
    margins.append(margin)
    heights.append(height)
    boot = rig.matrix_world @ rig.pose.bones["shoe1"].matrix
    feet.append(np.vstack((boot.translation[:], (boot @ Vector((0, .19, -.091)))[:], posed[studs, :3])))
    trajectory.append([o.matrix_world.translation[:] for o in flecks])
    scales.append([o.scale.x for o in flecks])

feet = np.array(feet)
planted = feet[34:39]  # Blender frames 35-39 inclusive
drift = np.linalg.norm(planted - planted[:1], axis=2).max(axis=0)
assert drift.max() < .01 and np.abs(planted[:, 2:, 2]).max() < .01
print("Min margins L/B/R/T (pixels)", np.round(np.min(margins, axis=0), 1),
      "frame height range", round(min(heights), 3), round(max(heights), 3))
print(f"World drift (yd) ankle {drift[0]:.8f}, toe {drift[1]:.8f}, {len(studs)} stud vertices {drift[2:].max():.8f}")
print("Max football center (yd) and axis errors", np.max(ball_errors, axis=0))

# The foot first leaves the ground in the frame following the push-off
# marker. Flecks wake with a short stagger and fall under gravity at 48 Hz.
lift = next(i + 1 for i in range(36, len(feet)) if feet[i, 1, 2] > .009)
assert release == lift - 1, f"Push-off {release} vs first free toe {lift}"
assert feet[release-1, 0, 2] > .13, "Heel did not rise before release"
assert np.linalg.norm(feet[release-1, 1] - feet[36, 1]) < .01, "Front stud drift during heel rise"
positions = np.asarray(trajectory)
visible = np.asarray(scales) > 1e-5
assert visible.any(axis=0).all() and not visible[-1].any()
first = visible.argmax(axis=0) + 1
last = len(records) - visible[::-1].argmax(axis=0)
assert first.min() >= release - 1 and first.max() <= release + 1
assert (last - first >= 3).all() and np.array_equal(visible.sum(axis=0), last - first + 1)
assert positions[:, :, 2][visible].min() > 0
toe = feet[release-1, 1, :2]
offset = np.linalg.norm(positions[0, :, :2] - toe, axis=1)
assert offset.max() < .12, "Flecks originate away from the planted foot"
for j, (begin, end) in enumerate(zip(first, last)):
    airborne = positions[begin + 1:end, j, 2]
    assert len(airborne) >= 3
    np.testing.assert_allclose(np.diff(airborne, n=2) * 48**2, -9.81 / .9144, atol=.003)
print(f"{len(flecks)} flecks appear on frames {first.min()}-{first.max()}, push-off {release}, "
      f"toe lifts {lift}, last visible frame {last.max()}, peak {positions[:, :, 2].max():.3f} yd")
print("Verified 72 poses, jersey folds, world-space ball and cleat placement, framing and turf timing.")
