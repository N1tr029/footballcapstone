"""Apply the Unity solver's absolute joint transforms in Blender coordinates."""
from mathutils import Quaternion, Vector
from jersey import key_folds


def vector(v):
    return Vector((v["X"], v["Z"], v["Y"]))


def pose(record):
    rotations = []
    for j in record["pose"]:
        q = j["Rotation"]
        rot = Quaternion((q["W"], -q["X"], -q["Z"], -q["Y"]))
        rotations.append((rot, vector(j["Point"])))
    for base in (3, 9):
        for a, b, t in ((base, base+1, .5), (1, base+3, .35), (base+3, base+4, .5)):
            rotations.append((rotations[a][0].slerp(rotations[b][0], t), rotations[b][1]))
    return rotations


def key_pose(rig, cloth, record, frame):
    mapping = pose(record)
    key_folds(cloth, mapping[0][0], mapping[1][0], frame)
    for bone, (q, p) in zip(rig.pose.bones, mapping, strict=True):
        transform = q.to_matrix().to_4x4()
        transform.translation = p
        bone.matrix = transform
        bone.keyframe_insert("location", frame=frame)
        bone.keyframe_insert("rotation_quaternion", frame=frame)
