"""Compare the packed Unity resources to the Blender scene and C# solver output."""
import json
import struct
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Quaternion

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from jersey import fold_weights

resources = root / "Assets/Resources/Hindsight"
bpy.ops.wm.open_mainfile(filepath=str(root / "Studio/Varsity.blend"))
scene = bpy.context.scene
player = bpy.data.objects["Varsity"]
ball = bpy.data.objects["Football"]
rig = bpy.data.objects["Player"]
source = Path(tempfile.gettempdir()) / "HindsightMotion"
stride = json.loads((source / "Rush.json").read_text())
assert len(stride) == scene.frame_end == 48
assert len(rig.pose.bones) == 21
assert all(im.packed_file for im in bpy.data.images if im.source == "FILE" and im.filepath)


def check_payload(name, obj):
    is_player = obj == player
    with (resources / (name + ".bytes")).open("rb") as stream:
        if is_player:
            signature, bones, count, triangles = struct.unpack("<4sIII", stream.read(16))
            assert signature == b"HSA2" and bones == 21
            pivots = np.frombuffer(stream.read(bones * 12), "<f4").reshape(-1, 3)
            np.testing.assert_allclose(pivots, np.array([b.head_local[:] for b in rig.data.bones])[:, [0, 2, 1]], atol=1e-6)
            layout = np.dtype([("pos","<3f"),("normal","<3f"),("joint","2u1"),("blend","<f"),("ao","<f")])
        else:
            signature, count, triangles = struct.unpack("<4sII", stream.read(12))
            assert signature == b"HSB1"
            layout = np.dtype([("pos","<3f"),("normal","<3f")])
        points = np.frombuffer(stream.read(count * layout.itemsize), layout)
        faces = np.frombuffer(stream.read(), [("indices","<3H"),("tag","u1")])
        assert len(faces) == triangles and faces["indices"].max() < count
        assert faces["tag"].max() < len(obj.data.materials)
        assert np.isfinite(points["normal"]).all()
        np.testing.assert_allclose(points["pos"], np.array([v.co[:] for v in obj.data.vertices])[:, [0, 2, 1]], atol=1e-6)
        if is_player:
            assert points["joint"].max() < bones
            for field in ["blend", "ao"]:
                assert points[field].min() >= 0 and points[field].max() <= 1
        print(name, count, "vertices", triangles, "triangles")


def check_folds():
    mesh = player.data
    keys = list(mesh.shape_keys.key_blocks)
    assert [k.name for k in keys] == ["Basis", "Gather left", "Gather right", "Compress"]
    packed = (resources / "Folds.bytes").read_bytes()
    magic, start, size, count = struct.unpack_from("<4sIII", packed)
    assert magic == b"HSF1" and count == 3 and size > 0 and start + size <= len(mesh.vertices)
    assert len(packed) == 16 + count * size * 6 * 4
    # Unity stores position and normal deltas on the affected range only.
    # Expand the rest with zero so changes outside that range also fail.
    deltas = np.zeros((count, len(mesh.vertices), 6), dtype=np.float32)
    deltas[:, start:start + size] = np.frombuffer(packed, "<f4", offset=16).reshape(count, size, 6)
    assert np.isfinite(deltas).all()

    def shape(key):
        xyz = np.array([p.co[:] for p in key.data])
        normals = np.array(key.normals_vertex_get()).reshape(-1, 3)
        assert np.isfinite(xyz).all() and np.isfinite(normals).all()
        return np.concatenate((xyz, normals), axis=1)[:, [0, 2, 1, 3, 5, 4]]

    basis = shape(keys[0])
    for key, delta in zip(keys[1:], deltas):
        assert key.relative_key == keys[0] and not key.mute
        assert np.any(delta[:, :3]) and np.any(delta[:, 3:])
        np.testing.assert_allclose(delta, shape(key) - basis, atol=1e-6, err_msg=key.name)
    print("Verified", count, "jersey shapes with", size, "position and normal deltas each.")
    return keys[1:]


def solver_pivots(pose):
    # Rush.json contains the 15 solved pivots. AthleteSkin.Apply constructs
    # the six remaining knee, shoulder pad and elbow pivots on the Unity side.
    assert len(pose) == 15
    points, rotations = [], []
    for joint in pose:
        p, q = joint["Point"], joint["Rotation"]
        points.append([p["X"], p["Z"], p["Y"]])
        rotations.append(Quaternion((q["W"], -q["X"], -q["Z"], -q["Y"])))
    for base in (3, 9):
        for parent, child, t in ((base, base + 1, .5), (1, base + 3, .35),
                                 (base + 3, base + 4, .5)):
            points.append(points[child])
            rotations.append(rotations[parent].slerp(rotations[child], t))
    return points, rotations


check_payload("Varsity", player)
check_payload("Leather", ball)
folds = check_folds()
activation = []
for i, frame in enumerate(stride):
    scene.frame_set(i + 1)
    assert not ball.hide_render
    points, rotations = solver_pivots(frame["pose"])
    for point, rotation, bone in zip(points, rotations, rig.pose.bones, strict=True):
        context = f"Frame {i + 1}, {bone.name}"
        np.testing.assert_allclose(bone.head[:], point, atol=1e-5, err_msg=context)
        # Compare rotation matrices because q and -q encode the same orientation.
        np.testing.assert_allclose(np.array(bone.matrix.to_3x3()), np.array(rotation.to_matrix()),
                                   atol=1e-5, err_msg=context)
    weights = [key.value for key in folds]
    np.testing.assert_allclose(weights, fold_weights(*rotations[:2]), atol=1e-5,
                               err_msg=f"Jersey activation at frame {i + 1}")
    activation.append(weights)
    p = frame["center"]
    np.testing.assert_allclose(ball.location[:], [p["X"],p["Z"],p["Y"]], atol=1e-5)
    axis = frame["axis"]
    np.testing.assert_allclose(ball.matrix_world.to_3x3().col[1][:], [axis["X"],axis["Z"],axis["Y"]], atol=1e-5)
scene.frame_set(49)
assert ball.hide_render
assert (np.ptp(activation, axis=0) > 0).all(), "Inactive jersey shape in the stride"
print("Verified 21 pivot positions and rotations, jersey activation and ball transforms on all 48 frames.")
