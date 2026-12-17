"""Blender smoke test. Pass the isolated import root after --."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "blender/scripts"))
import generate_house_materials as materials
from place_furniture import FurnitureCatalog, place_furniture_item

root = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
materials.BLENDER_ROOT = str(root)
bpy.ops.wm.read_factory_settings(use_empty=True)
catalog = FurnitureCatalog(str(root))
meta = catalog.find_asset("sofa", preferred_id="ph_sofa_02")
assert meta["id"] == "ph_sofa_02"
obj = place_furniture_item(meta, [0, 0, 0], base_blender_dir=str(root))
assert not obj.get("archgen_asset_load_failed")
finish = json.loads((root / "metadata/ph_dark_wooden_planks_floor.json").read_text())
mat = materials.catalog_texture_material("Check Oak", {"s3_key": finish["texture_file"]})
bsdf = mat.node_tree.nodes["Principled BSDF"]
assert all(bsdf.inputs[k].is_linked for k in ("Base Color", "Normal", "Roughness"))
bpy.ops.mesh.primitive_plane_add(size=4)
bpy.context.object.data.materials.append(mat)
target = root / "check.glb"
bpy.ops.export_scene.gltf(filepath=str(target), export_format="GLB")
data = target.read_bytes()
doc = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
oak = next(m for m in doc["materials"] if m["name"] == "Check Oak")
assert "normalTexture" in oak and "metallicRoughnessTexture" in oak["pbrMetallicRoughness"]
assert all("uri" not in image for image in doc["images"])
print("Verified textured sofa placement and PBR floor export", len(data), "bytes")
