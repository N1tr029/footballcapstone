"""Bake the supplied CC0 stadium into Unity's built-in OBJ import format.

The soccer pitch, soccer goals, dugouts and advertising boards are removed. A
uniform scale fits the existing yard-accurate American football field inside the
stadium; replay coordinates and the field mesh are never scaled or moved.
"""
from pathlib import Path
import json
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "packages/replay-engine/hindsight/Assets/Art/Environment"


def main():
    source = trimesh.load_scene(ART / "Stadium.glb")
    pitches = []
    for node in source.graph.nodes_geometry:
        transform, key = source.graph[node]
        if key.startswith("Pitch") and not key.startswith("Pitch surround"):
            mesh = source.geometry[key].copy(); mesh.apply_transform(transform); pitches.append(mesh.bounds)
    if not pitches:
        raise ValueError("stadium has no identifiable pitch reference")
    bounds = np.array(pitches); low = bounds[:, 0].min(axis=0); high = bounds[:, 1].max(axis=0)
    size = high-low; rotate = np.eye(4)
    if size[2] > size[0]:
        rotate[:3,:3] = [[0,0,1],[0,1,0],[-1,0,0]]
        size[[0,2]] = size[[2,0]]
    scale = max(132/size[0], (160/3+14)/size[2])
    center = (low+high)/2; center[1] = low[1]
    transform = trimesh.transformations.translation_matrix([60,0,160/6])
    transform = transform @ np.diag([scale,scale,scale,1]) @ rotate @ trimesh.transformations.translation_matrix(-center)
    target = trimesh.Scene()
    excluded = ("Pitch", "Goals", "Dugouts", "Perimeter boards")
    removed = []; kept = []
    for node in source.graph.nodes_geometry:
        matrix, key = source.graph[node]
        if key.startswith(excluded):
            removed.append(key); continue
        target.add_geometry(source.geometry[key].copy(), node_name=key, geom_name=key, transform=transform @ matrix)
        kept.append(key)
    output = ART / "FootballStadium"
    output.mkdir(exist_ok=True)
    obj, resources = trimesh.exchange.obj.export_obj(target, return_texture=True, mtl_name="Stadium.mtl")
    (output / "Stadium.obj").write_text(obj.rstrip()+"\n")
    for name, data in resources.items():
        (output / name).write_bytes(data if isinstance(data,bytes) else data.encode())
    report = {"source":"../Stadium.glb","copyright":"Innerscene Corp; embedded CC0 1.0 dedication",
              "fieldUnits":"yards","uniformScale":float(scale),"removed":removed,"kept":kept,
              "triangles":sum(len(m.faces) for m in target.geometry.values()),"bounds":target.bounds.tolist()}
    (output / "conversion.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))


if __name__ == "__main__": main()
