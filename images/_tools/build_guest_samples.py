"""Rebuild the two guest showcases from approved ArchGen plans and catalog assets."""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "backend" / "tests"))

from run_blender_integration import exported_nodes
from utils.architectural_preflight import _door_clearance_boxes, _room_box, _rotated_footprint, validate_and_repair_design
from utils.architectural_schema_v3 import validate_schema_v3
from utils.blender_service import adapt_gemini_to_blender_layout


PROJECTS = ROOT / "images" / "projects"
SAMPLES = {
    "single-storey": ("test_1_single_storey", "Cedar Court", "modern_minimalist", "01", (1.16, 1.52, .96)),
    "double-storey": ("test_2_two_storey", "Juniper House", "contemporary", "02", (1.67, 2.72, .83)),
}


def overlap(a, b, clearance=0):
    return all(a[i] < b[i + 2] + clearance and b[i] < a[i + 2] + clearance for i in (0, 1))


def surface_item(room, asset, category, dimensions, x, y, rotation=0, **mount):
    return {
        "id": f"showcase_{category}_{room['id']}", "asset_id": asset, "asset": category, "category": category,
        "name": asset.replace("_", " ").title(), "room_id": room["id"],
        "position": {"x": round(x, 3), "y": round(y, 3), "z": room["position"]["z"]},
        "dimensions": dict(zip(("width", "depth", "height"), dimensions)),
        "rotation": rotation, "client_edited_3d": True, "placement_hint": "user_exact", **mount,
    }


def available_position(floor, room, asset, category, dimensions, *, avoid_furniture=True):
    x0, y0, x1, y1 = _room_box(room)
    mid_x, mid_y = (x0 + x1) / 2, (y0 + y1) / 2
    blocked = _door_clearance_boxes(floor, room["id"], {r["id"]: r for r in floor["rooms"]})
    items = [item for item in floor["furniture"] if item["room_id"] == room["id"] and not item.get("ceiling_mounted")]
    for item in items if avoid_furniture else ():
        p = item["position"]
        w, d = _rotated_footprint(item)
        blocked.append((p["x"] - w / 2, p["y"] - d / 2, p["x"] + w / 2, p["y"] + d / 2))
    candidates = []
    for rotation in (0, 90):
        w, d = dimensions[:2] if rotation == 0 else dimensions[1::-1]
        # The dining assembly includes the chair backs, not just the tabletop.
        lo_x, hi_x = x0 + w / 2 + .26, x1 - w / 2 - .26
        lo_y, hi_y = y0 + d / 2 + .26, y1 - d / 2 - .26
        for ix in range(math.floor((hi_x - lo_x) / .10) + 1):
            for iy in range(math.floor((hi_y - lo_y) / .10) + 1):
                x, y = lo_x + ix * .10, lo_y + iy * .10
                box = (x - w / 2, y - d / 2, x + w / 2, y + d / 2)
                if any(overlap(box, other, .10) for other in blocked):
                    continue
                score = math.hypot(x - mid_x, y - mid_y)
                if category == "plant":
                    score = min(x - lo_x, hi_x - x) + min(y - lo_y, hi_y - y)
                candidates.append((score, x, y, rotation))
    if candidates:
        _, x, y, rotation = min(candidates)
        return surface_item(room, asset, category, dimensions, x, y, rotation)
    return None


def design_showcase(slug):
    source, name, style, table, dining_dims = SAMPLES[slug]
    design = json.loads((PROJECTS / source / "design.json").read_text(encoding="utf-8"))
    design["project"].update(name=name, style=style)
    design["style"] = style
    if "house" in design:
        design["house"]["style"] = style
    design["roof"].update(type="parapet", height=.72, overhang=.12, material="concrete_slab")
    design["architecture"] = {"layout_strategy": "central" if slug == "single-storey" else "mixed",
                              "ceiling_color": "#EEE9DF"}
    design["design_preferences"] = {"wall_material": "plaster", "exterior_color": "cream"}
    required = set()

    for floor in design["floors"]:
        for room in floor["rooms"]:
            kind = room["type"]
            finishes = room.setdefault("materials", {})
            finishes["walls"] = {"pattern": "paint", "color": "#F1EBDF"}
            if kind not in {"bathroom", "kitchen", "balcony", "terrace"}:
                finishes["floor"] = {"pattern": "wood_planks", "color": "#B48A63"}
            if kind == "dining_room":
                rid = room["id"]
                floor["furniture"] = [item for item in floor["furniture"] if not (
                    item["room_id"] == rid and item["category"] in {"dining_chair", "dining_table"}
                )]
                group = available_position(floor, room, f"dining_table_with_chairs_{table}", "dining_table", dining_dims)
                if not group:
                    raise ValueError(f"{slug}: no clear dining-set placement")
                required.add(group["id"])
                floor["furniture"].append(group)
                point = group["position"]
                floor["furniture"].append(surface_item(room, "ceiling_lamp_02", "ceiling_light", (.29, .29, .43),
                                                       point["x"], point["y"], ceiling_mounted=True))
            if kind == "living_room":
                plant = available_position(floor, room, "indoor_plant_01", "plant", (.53, .51, .52))
                if plant:
                    floor["furniture"].append(plant)
                rug = available_position(floor, room, "persian_qashqai_rug_03", "rug", (1.71, 1.11, .007),
                                         avoid_furniture=False)
                if rug:
                    floor["furniture"].append(rug)
                x0, y0, x1, y1 = _room_box(room)
                floor["furniture"].append(surface_item(room, "ceiling_lamp_01", "ceiling_light", (.58, 1.2, .082),
                                                       (x0 + x1) / 2, (y0 + y1) / 2, ceiling_mounted=True))
        for stair in [*floor.get("stairs", []), *floor.get("stair_openings", [])]:
            stair["finish"] = "timber_charcoal"

    # Frame the entrance on either side of the path. Longitude is picked
    # against the wall while keeping the full planter outside the walk lane.
    path_end = design["exterior"]["entrance_path"]["end"]
    planters = design["exterior"].setdefault("assets", [])
    for index, sign in enumerate((-1, 1), 1):
        x, y = path_end["x"] + sign * 1.40, path_end["y"] - .63
        asset = surface_item({"id": "exterior_ground", "position": {"z": 0}}, "giardino_urn__roses_02",
                             "plant", (.60, .60, .80), x, y)
        asset["id"] += f"_{index}"
        planters.append(asset)

    canonical, report = validate_and_repair_design(design)
    valid, reasons = validate_schema_v3(canonical)
    if not valid or report["critical_errors"]:
        raise ValueError(f"{slug}: {reasons + report['critical_errors']}")
    if not required <= {item["id"] for item in canonical["furniture"]}:
        raise ValueError(f"{slug}: the dining group was lost in validation")
    return canonical, required


def build(slug, blender):
    design, dining = design_showcase(slug)
    layout = adapt_gemini_to_blender_layout(design, project_id=f"guest_{slug}", version_num=1)
    output = PROJECTS / f"guest_{slug.replace('-', '_')}"
    with tempfile.TemporaryDirectory(prefix=".guest_showcase_", dir=ROOT) as directory:
        temp = Path(directory)
        (temp / "input.json").write_text(json.dumps(layout), encoding="utf-8")
        process = subprocess.run(
            [blender, "--background", "--factory-startup", "--python-exit-code", "1",
             "--python", str(ROOT / "blender" / "scripts" / "generate_house.py"),
             "--", "--input", str(temp / "input.json"), "--output", str(temp / "model.glb")],
            env={**os.environ, "TEMP": directory, "TMP": directory, "TMPDIR": directory},
            text=True, capture_output=True, timeout=600,
        )
        if process.returncode:
            raise RuntimeError(f"{slug}: Blender failed\n{process.stdout[-4000:]}\n{process.stderr[-2000:]}")
        nodes = exported_nodes(temp / "model.glb")
        instances = {node.get("extras", {}).get("archgen_instance_id") for node in nodes}
        if not set(layout["expected_inventory"]["furniture_ids"]) <= instances or not dining <= instances:
            raise ValueError(f"{slug}: the export lost reviewed furniture")
        if slug == "double-storey" and not any(node.get("extras", {}).get("archgen_stair_guard_for") for node in nodes):
            raise ValueError(f"{slug}: the export lost its upper stair guards")
        output.mkdir(exist_ok=True)
        (temp / "model.glb").replace(output / "model.glb")
        (output / "design.json").write_text(json.dumps(design, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{slug}: {len(instances - {None})} furniture instances, {len(nodes)} GLB nodes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender", required=True)
    parser.add_argument("--sample", choices=tuple(SAMPLES))
    args = parser.parse_args()
    for sample in (args.sample,) if args.sample else SAMPLES:
        build(sample, args.blender)
