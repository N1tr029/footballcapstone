"""Pack the 48 Hz C# drill as browser skin transforms in field coordinates.

Each frame has 24 values for the camera and material animation, followed
by 21 column-major skin matrices and one rigid transform for the ball.
The web viewer loads the original runtime vertices and morphs separately.
"""
from pathlib import Path
import json
import math
import struct
import sys
import tempfile

import bpy  # Initializes mathutils when running outside Blender.
from mathutils import Matrix, Quaternion, Vector

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from studio_motion import pose, vector
from jersey import fold_weights

frames = json.loads((Path(tempfile.gettempdir()) / "HindsightMotion/Cut.json").read_text())
assert len(frames) == 72
with (root / "Assets/Resources/Hindsight/Varsity.bytes").open("rb") as src:
    magic, count, _, _ = struct.unpack("<4sIII", src.read(16))
    assert (magic, count) == (b"HSA2", 21)
    rest = [Vector(struct.unpack("<3f", src.read(12))) for _ in range(count)]

swap = Matrix(((1,0,0), (0,0,1), (0,1,0)))
origins = [swap @ vector(f["origin"]) for f in frames]


def pack_frame(i, frame):
    bones = pose(frame)
    bones.append((vector(frame["axis"]).to_track_quat("Y", "Z"), vector(frame["center"])))
    yaw = Quaternion((0, 0, 1), -math.radians(frame["angle"])).to_matrix()
    matrices, joints = [], []
    for k, (rot, pos) in enumerate(bones):
        pivot = origins[i] + swap @ yaw @ pos
        joints.append(pivot)
        m = (swap @ yaw @ rot.to_matrix() @ swap).to_4x4()
        m.translation = pivot - m.to_3x3() @ rest[k] if k < count else pivot
        assert abs(m.determinant()-1) < .00001
        matrices.extend(x for col in m.col for x in col)
    lo, hi = max(0, i-1), min(len(frames)-1, i+1)
    speed = (origins[hi] - origins[lo]).length * 48 / (hi-lo)
    toe = joints[11] + swap @ yaw @ (bones[11][0] @ Vector((0, .19, -.091)))
    info = [*origins[i], *fold_weights(bones[0][0], bones[1][0]),
            *joints[2], *joints[5], *joints[11], *joints[21],
            *toe, speed, joints[0].y, frame["angle"]]
    return struct.pack("<376f", *info, *matrices)


with (root / "Studio/Cut.bin").open("wb") as out:
    out.write(struct.pack("<4sIII", b"HSP1", len(frames), 48, 376))
    for i, f in enumerate(frames):
        out.write(pack_frame(i, f))
