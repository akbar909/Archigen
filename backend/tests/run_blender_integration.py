"""Headless Blender integration matrix for the canonical ArchiGen pipeline."""

import argparse
import copy
import json
import os
import subprocess
import struct
import sys
import tempfile


BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO_ROOT = os.path.dirname(BACKEND_ROOT)
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils.architectural_preflight import validate_and_repair_design
from utils.architectural_concepts import design_similarity
from utils.architectural_schema_v3 import validate_schema_v3
from utils.architectural_refinement import apply_targeted_refinement
from utils.blender_service import adapt_gemini_to_blender_layout
from utils.gemini import generate_home_design
from utils.layout_engine import ArchitecturalLayoutEngine
from utils.wizard_constraints import build_wizard_layout_constraints


SCENARIOS = [
    ("reported_11x12_single_floor", ["living_room", "kitchen", "bedroom", "bathroom"], (11, 12), 1),
    ("multi_bed_bath", ["living_room", "kitchen", "bedroom", "bedroom", "bedroom", "bathroom", "bathroom"], (18, 22), 1),
    ("narrow_corridor", ["foyer", "corridor", "living_room", "kitchen", "bedroom", "bathroom"], (12, 22), 1),
    ("same_wall_openings", ["bedroom", "bathroom"], (12, 14), 1),
    ("multi_floor_stairs", ["living_room", "kitchen", "bedroom", "bedroom", "master_bedroom", "bathroom", "master_bathroom"], (16, 20), 2),
    ("varied_furniture", ["living_room", "dining_room", "kitchen", "home_office", "bedroom", "bathroom"], (17, 20), 1),
    ("three_floor_vertical_core", ["living_room", "kitchen", "bedroom", "bedroom", "bedroom", "bathroom", "bathroom", "home_office"], (18, 24), 3),
    ("four_floor_vertical_core", ["living_room", "kitchen", "bedroom", "bedroom", "bedroom", "bathroom", "bathroom", "home_office"], (18, 24), 4),
    ("wide_plot_variant", ["garage", "living_room", "dining_room", "kitchen", "bedroom", "bathroom"], (22, 16), 1),
    ("deterministic_repeat", ["living_room", "kitchen", "bedroom", "bathroom"], (14, 18), 1),
    ("balanced_two_storey_wizard", [], (12.19, 18.29), 2),
    ("compact_north_25x40_two_storey", [], (7.62, 12.19), 2),
]

CONCEPTS = [
    ("l_shaped", "brutalist", 2, ("living_room", "dining_room", "kitchen", "bedroom", "bathroom", "home_office", "bedroom", "bathroom", "balcony")),
    ("u_shaped", "tropical", 1, ("living_room", "dining_room", "kitchen", "bedroom", "bathroom", "home_office", "bedroom", "bathroom")),
    ("courtyard", "mediterranean", 1, ("living_room", "kitchen", "bedroom", "bathroom", "home_office")),
    ("central", "modern_minimalist", 2, ("living_room", "dining_room", "kitchen", "bedroom", "bathroom", "home_office", "bedroom", "bathroom", "balcony")),
    ("open_plan", "contemporary", 1, ("living_room", "dining_room", "kitchen", "bedroom", "bathroom")),
    ("linear", "scandinavian", 1, ("living_room", "bedroom", "kitchen", "bathroom")),
    ("mixed", "contemporary", 2, ("living_room", "dining_room", "kitchen", "bedroom", "bathroom", "home_office", "bedroom", "bathroom", "balcony")),
]


def exported_nodes(glb_path):
    """Read the GLB JSON chunk and return the exported nodes."""
    with open(glb_path, "rb") as handle:
        magic, version, total_length = struct.unpack("<4sII", handle.read(12))
        if magic != b"glTF" or version != 2:
            raise AssertionError(f"Invalid GLB header: {glb_path}")
        while handle.tell() < total_length:
            chunk_length, chunk_type = struct.unpack("<II", handle.read(8))
            chunk = handle.read(chunk_length)
            if chunk_type != 0x4E4F534A:
                continue
            document = json.loads(chunk.decode("utf-8").rstrip(" \t\r\n\x00"))
            return document.get("nodes", [])
    raise AssertionError(f"GLB JSON chunk not found: {glb_path}")


def make_layout(name, room_types, plot, floors, style=None, compare_to=()):
    if style:
        design = _normalize_concept(name, room_types, plot, floors, style)
        for previous in compare_to:
            if design_similarity(previous, design) >= .92:
                raise AssertionError(f"{name}: layout is too similar to {previous['architecture']['layout_strategy']}")
        compare_to.append(design)
    elif name == "compact_north_25x40_two_storey":
        from test_prompt_floor_program import DOUBLE_STOREY_PROMPT
        from utils.gemini_normalization import _normalize_design, _validate_home_design_schema
        design = _normalize_design({"style": "modern", "rooms": []}, DOUBLE_STOREY_PROMPT)
        valid, errors = _validate_home_design_schema(design)
        if not valid:
            raise AssertionError(f"{name}: generation failed: {errors}")
    elif name == "balanced_two_storey_wizard":
        wizard = {
            "plot": {
                "width": "40", "length": "60", "unit": "ft", "floors": 2,
                "buildingType": "house", "orientation": "north", "roadAccess": "front",
                "coverage": "60", "setbacks": {"front": "10", "rear": "6", "left": "4", "right": "4"},
            },
            "design": {
                "architecturalStyle": "modern", "roofType": "flat", "exteriorColor": "white",
                "wallMaterial": "plaster", "interiorStyle": "contemporary", "flooringMaterial": "tile",
                "furniture": "fully_furnished", "designPriority": "balanced", "budget": "standard",
            },
            "rooms": [
                {"type": "living_room", "count": 1, "floor": 0, "preferredSize": "large", "preferredLocation": "front"},
                {"type": "drawing_room", "count": 1, "floor": 0, "preferredSize": "medium", "preferredLocation": "front"},
                {"type": "dining_room", "count": 1, "floor": 0},
                {"type": "kitchen", "count": 1, "floor": 0, "preferredSize": "medium", "preferredLocation": "back"},
                {"type": "master_bedroom", "count": 1, "floor": 0, "preferredSize": "large", "preferredLocation": "back", "attachedBathroom": True},
                {"type": "bathroom", "count": 1, "floor": 0, "preferredSize": "small"},
                {"type": "garage", "count": 1, "floor": 0, "preferredSize": "medium", "preferredLocation": "front"},
                {"type": "storage_room", "count": 1, "floor": 0, "preferredSize": "small"},
                {"type": "bedroom", "count": 3, "floor": 1, "preferredSize": "medium", "attachedBathroom": True},
                {"type": "study_room", "count": 1, "floor": 1, "preferredSize": "medium", "preferredLocation": "front"},
                {"type": "prayer_room", "count": 1, "floor": 1, "preferredSize": "small"},
                {"type": "laundry_room", "count": 1, "floor": 1, "preferredSize": "small", "preferredLocation": "back"},
                {"type": "balcony", "count": 1, "floor": 1, "preferredSize": "medium", "preferredLocation": "front"},
                {"type": "terrace", "count": 1, "floor": 1, "preferredSize": "medium", "preferredLocation": "back"},
            ],
            "features": {
                "front_garden": True, "boundary_wall": True, "entrance_gate": True,
                "car_parking": True, "exterior_lighting": True, "solar_panels": True,
            },
            "featureConfigs": {"car_parking": {"parkingSpaces": 1}},
            "specialRequirements": "",
        }
        design = generate_home_design(
            "Balanced two-storey wizard integration test",
            constraints_prompt="Ground + 1 Floor",
            layout_constraints=build_wizard_layout_constraints(wizard),
        )
    else:
        requirements = {
            "project_name": name,
            "plot": {"width": plot[0], "depth": plot[1]},
            "floors": floors,
            "rooms": [{"id": f"{name}_room_{index}", "type": room_type} for index, room_type in enumerate(room_types, 1)],
        }
        design = ArchitecturalLayoutEngine(unit="meters").generate_layout(requirements)
    if name == "same_wall_openings":
        floor = design["floors"][0]
        source = floor["doors"][0]
        window = copy.deepcopy(source)
        window.update({"id": "same_wall_window", "type": "window", "width": 1.0, "height": 1.1, "sill_height": 0.9})
        floor["windows"].append(window)
    canonical, report = validate_and_repair_design(design, repair=True)
    if report["critical_errors"]:
        raise AssertionError(f"{name}: preflight failed: {report['critical_errors']}")
    if name == "reported_11x12_single_floor":
        canonical, refinement = apply_targeted_refinement(
            canonical,
            "room one window from bedroom which is back side of bed",
        )
        if not canonical or refinement["errors"]:
            raise AssertionError(f"{name}: refinement failed: {refinement}")
    layout = adapt_gemini_to_blender_layout(canonical, project_id=f"integration_{name}", version_num=1)
    layout["house_id"] = f"integration_{name}"
    return layout


def _normalize_concept(name, room_types, plot, floors, style):
    from utils.gemini_normalization import _normalize_design, _validate_home_design_schema
    seed = {
        "house": {"floors": floors, "style": style},
        "site": {"plot": {"width": plot[0], "depth": plot[1]}, "road": {"side": "south"}},
        "architecture": {"layout_strategy": name},
        "rooms": [{"id": f"{name}_{i}", "type": kind} for i, kind in enumerate(room_types)],
    }
    design = _normalize_design(seed, layout_constraints={"style": style, "layout_strategy": name})
    valid, errors = validate_schema_v3(design)
    valid_home, home_errors = _validate_home_design_schema(design)
    architecture = design["architecture"]
    if not valid or not valid_home or architecture["layout_strategy"] != name:
        raise AssertionError(f"{name}: concept/schema failed: {architecture['layout_strategy']}, {errors + home_errors}")
    if "balcony" in room_types and not architecture["balconies"]:
        raise AssertionError(f"{name}: no guarded accessible balcony")
    if name == "open_plan" and not any(door["type"] == "open_passage" for door in design["doors"]):
        raise AssertionError(f"{name}: no open passage between social rooms")
    if name == "l_shaped" and architecture["floors"][1]["projections"]:
        raise AssertionError(f"{name}: a style alone must not generate an upper projection")
    if name == "courtyard" and not any(room.get("open_air") and room["type"] == "garden" for room in design["rooms"]):
        raise AssertionError(f"{name}: no accessible open-air courtyard")
    return design


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--concepts", action="store_true", help="Run the architectural concept and envelope matrix.")
    parser.add_argument("--start", type=int, default=1)
    args = parser.parse_args()
    generate_script = os.path.join(REPO_ROOT, "blender", "scripts", "generate_house.py")
    cases = [(name, rooms, (18, 20), floors, style) for name, style, floors, rooms in CONCEPTS] if args.concepts else SCENARIOS
    end = max(1, min(args.limit or len(cases), len(cases)))
    start = max(0, min(args.start - 1, end - 1))
    scenarios = cases[start:end]
    compared = []

    with tempfile.TemporaryDirectory(prefix=".archigen_blender_test_", dir=REPO_ROOT) as temp_dir:
        for index, (name, rooms, plot, floors, *styles) in enumerate(scenarios, start + 1):
            layout = make_layout(name, rooms, plot, floors, style=styles[0] if styles else None, compare_to=compared)
            input_path = os.path.join(temp_dir, f"{name}.json")
            output_path = os.path.join(temp_dir, f"{name}.glb")
            with open(input_path, "w", encoding="utf-8") as handle:
                json.dump(layout, handle)
            print(f"[{index}/{end}] {name}: Blender generation started", flush=True)
            process_env = os.environ.copy()
            process_env["TEMP"] = temp_dir
            process_env["TMP"] = temp_dir
            process_env["TMPDIR"] = temp_dir
            process = subprocess.run(
                [args.blender, "--background", "--factory-startup", "--python-exit-code", "1", "--python", generate_script,
                 "--", "--input", input_path, "--output", output_path],
                capture_output=True,
                text=True,
                timeout=600,
                env=process_env,
            )
            if process.returncode != 0:
                raise RuntimeError(f"{name}: Blender failed\n{process.stdout[-3000:]}\n{process.stderr[-3000:]}")
            if not os.path.isfile(output_path) or os.path.getsize(output_path) < 1000:
                raise RuntimeError(f"{name}: GLB was not produced")
            expected = layout["expected_inventory"]["furniture_count"]
            marker = f"Verified furniture inventory: {expected}/{expected}"
            if marker not in process.stdout:
                raise RuntimeError(f"{name}: scene inventory was not verified\n{process.stdout[-3000:]}")
            expected_ids = {str(item_id) for item_id in layout["expected_inventory"]["furniture_ids"]}
            extras = [node.get("extras", {}) for node in exported_nodes(output_path)]
            exported_ids = {str(meta["archgen_instance_id"]) for meta in extras
                            if meta.get("archgen_entity_type") == "furniture" and "archgen_instance_id" in meta}
            missing_metadata = sorted(expected_ids - exported_ids)
            if missing_metadata:
                raise RuntimeError(
                    f"{name}: exported GLB lost selectable furniture metadata: {missing_metadata}"
                )
            architecture = layout.get("architecture", {})
            if "roof_sections" in architecture:
                decks = {meta["archgen_roof_section"] for meta in extras if "archgen_roof_section" in meta}
                guards = {meta.get("archgen_wall_id") for meta in extras if meta.get("archgen_balcony_guard")}
                if decks != set(range(len(architecture["roof_sections"]))) or any(
                    not guards.issuperset(b["guard_wall_ids"]) for b in architecture["balconies"]
                ):
                    raise RuntimeError(f"{name}: GLB lost roof or balcony geometry")
            print(f"[{index}/{end}] {name}: PASS ({os.path.getsize(output_path)} bytes, {expected} furniture)", flush=True)
    print(f"All {len(scenarios)} selected Blender integration scenarios passed.", flush=True)


if __name__ == "__main__":
    main()
