"""Shared rotation-driven compression of the padded jersey."""
from mathutils import Vector

def fold_weights(hips, chest):
    local=hips.inverted() @ chest @ Vector((0,1,0))
    twist=max(-1,min(1,local.x*2.3))
    return [max(0,-twist),max(0,twist),max(0,min(1,-local.z*1.45))]

def key_folds(mesh,hips,chest,frame):
    for key,value in zip(list(mesh.shape_keys.key_blocks)[1:],fold_weights(hips,chest)):
        key.value=value
        key.keyframe_insert("value",frame=frame)
