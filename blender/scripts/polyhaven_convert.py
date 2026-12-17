"""Run in factory-startup Blender only. Convert one validated glTF package."""
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def convert(folder, yaw, limit):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(folder / "model.gltf"))
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise ValueError("No meshes")
    rotation = Matrix.Rotation(math.radians(yaw), 4, "Z")
    transforms = [rotation @ obj.matrix_world for obj in meshes]
    triangles = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)
    if not triangles or triangles > 500000:
        raise ValueError(f"Unsafe geometry size: {triangles}")
    bpy.ops.object.select_all(action="DESELECT")
    for obj, transform in zip(meshes, transforms):
        obj.parent = None
        obj.matrix_world = transform
        obj.select_set(True)
        if triangles > limit and len(obj.data.polygons) > 100:
            bpy.context.view_layer.objects.active = obj
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            modifier = obj.modifiers.new("Web budget", "DECIMATE")
            modifier.ratio = 0.96 * limit / triangles
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    bpy.context.view_layer.update()
    points = [o.matrix_world @ Vector(p) for o in meshes for p in o.bound_box]
    lo, hi = [Vector([fn(axis) for axis in zip(*points)]) for fn in (min, max)]
    dims = hi - lo
    if not all(math.isfinite(x) and .01 < x < 12 for x in dims):
        raise ValueError(f"Check meter scale: {dims}")
    origin = (lo + hi) / 2
    origin.z = lo.z
    for obj in meshes:
        obj.location -= origin
    bpy.context.view_layer.update()
    bpy.ops.export_scene.gltf(filepath=str(folder / "model.glb"), export_format="GLB",
                              use_selection=True, export_animations=False, export_apply=True)
    (folder / "dimensions.json").write_text(json.dumps(dict(zip(
        ("width", "depth", "height"), [round(v, 5) for v in dims]))))


if __name__ == "__main__":
    path, angle, budget = sys.argv[sys.argv.index("--") + 1:]
    convert(Path(path), float(angle), int(budget))
