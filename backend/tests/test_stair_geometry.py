"""Regression coverage for stair geometry and generation-gating clearance."""

import copy
import importlib.util
import math
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.architectural_vertical import validate_vertical_circulation
from utils.architectural_validator import ArchitecturalValidator
from utils.stair_geometry import default_risers, minimum_stair_dimensions, stair_approach_box, stair_metrics


def two_storey_fixture():
    floors = []
    for level in range(2):
        floors.append({"id": f"floor_{level}", "level": level, "elevation": level * 3,
                       "rooms": [{"id": f"lobby_{level}", "type": "stair_lobby", "position": {"x": 0, "y": 0},
                                  "dimensions": {"width": 4, "depth": 7, "height": 3}}],
                       "stairs": [], "stair_openings": [], "furniture": [], "doors": [], "walls": []})
    stair = {"id": "stair_0_1", "type": "u_shaped", "position": {"x": .4, "y": 1.2, "z": 0},
             "dimensions": {"width": 2.2, "depth": 3.4, "height": 3},
             "clear_width": 1, "landing_depth": 1, "steps": 18, "risers": 18, "headroom": 2.1,
             "access_depth": 1, "connects": {"lower_floor": "floor_0", "upper_floor": "floor_1"}}
    floors[0]["stairs"].append(stair)
    opening = {"id": "void_1", "serves_stair_id": stair["id"], "position": {"x": .4, "y": 1.2, "z": 3},
               "dimensions": {"width": 2.2, "depth": 3.4, "height": .2}}
    floors[1]["stair_openings"].append(opening)
    return {"floors": floors}


def validate(design):
    report = {"critical_errors": [], "warnings": []}
    validate_vertical_circulation(design["floors"], design, report)
    return report["critical_errors"]


class StairGeometryTests(unittest.TestCase):
    COMPACT_INTEGRATED_PROMPT = (
        "Design a two-story home on a 30 ft wide x 40 ft deep plot. "
        "Integrate the staircase into an existing living, dining, or circulation area. "
        "Do not create a separate stair room."
    )

    def test_a_lobby_door_beyond_a_void_needs_a_walkable_bypass(self):
        design = two_storey_fixture()
        lower, upper = design["floors"]
        upper["stair_core"] = {}
        lower["stair_core"] = {}
        upper["stair_core"]["placement"] = "dedicated"
        upper["rooms"][0]["dimensions"]["width"] = 3.1
        upper["doors"] = [{"id": "rear_exit", "position": {"x": 1.5, "y": 7, "z": 3},
                           "width": .9, "connected_room_ids": ["lobby_1"], "swing": "outward_right"}]
        self.assertTrue(any("continuous 0.80 m walking path" in error for error in validate(design)))
        upper["rooms"][0]["dimensions"]["width"] = 4
        self.assertFalse(any("continuous 0.80 m walking path" in error for error in validate(design)))
        guards = upper["stair_openings"][0]["guard_edges"]
        south = [edge for edge in guards if edge["start"]["y"] == edge["end"]["y"] == 1.2]
        self.assertEqual(1, len(south))
        self.assertLessEqual(south[0]["end"]["x"], 1.59)

    def test_stair_host_choices_do_not_become_an_exact_room_program(self):
        from utils.gemini_prompt import build_generation_prompt, infer_layout_constraints

        for instruction in (self.COMPACT_INTEGRATED_PROMPT, self.COMPACT_INTEGRATED_PROMPT.upper(),
                            "Place the stairs in the living room or a hallway."):
            with self.subTest(instruction=instruction):
                constraints = infer_layout_constraints(instruction)
                self.assertEqual("integrated", constraints["stair_placement"])
                self.assertEqual({}, constraints["room_counts"])
                self.assertFalse(constraints["replace_room_program"])
                self.assertNotIn("EXACT ROOM PROGRAM", build_generation_prompt(instruction))

        constraints = infer_layout_constraints(
            "Design a two-story house with two bedrooms, a living room and a kitchen. "
            "Place the stairs inside the living room or dining area."
        )
        self.assertEqual({"bedroom": 2, "kitchen": 1, "living_room": 1}, constraints["room_counts"])
        self.assertTrue(constraints["replace_room_program"])
        self.assertNotIn("infer_integrated_home_program", constraints)
        self.assertNotIn("infer_integrated_home_program", infer_layout_constraints(
            self.COMPACT_INTEGRATED_PROMPT + " Include a laundry."
        ))

    def test_compact_integrated_prompt_generates_usable_rooms_and_clear_stairs(self):
        from utils.architectural_preflight import validate_and_repair_design
        from utils.gemini import generate_home_design

        # Reproduce the incomplete provider inventory that used to fill an
        # entire storey with each room mentioned as a possible stair host.
        seed = '{"rooms":[{"type":"living_room"},{"type":"dining_room"}]}'
        for suffix, stair_type in (("", "u_shaped"), (" Use a SINGLE-FLIGHT staircase.", "straight"),
                                   (" Use a DOUBLE-FLIGHT staircase.", "u_shaped")):
            with self.subTest(stair_type=stair_type), patch("utils.gemini._generate_gemini_text", return_value=seed):
                design = generate_home_design(self.COMPACT_INTEGRATED_PROMPT + suffix)
                self.assertEqual({"width": 9.14, "depth": 12.19}, design["site"]["plot"])
                lower, upper = design["floors"]
                stair, = lower["stairs"]
                self.assertEqual("integrated", stair["placement"])
                self.assertEqual(stair_type, stair["type"])
                self.assertEqual(stair["id"], upper["stair_openings"][0]["serves_stair_id"])
                if stair_type == "u_shaped":
                    self.assertEqual("right", stair["start_side"])
                    self.assertEqual(stair["start_side"], upper["stair_openings"][0]["start_side"])
                    stair_edge = stair["position"]["x"] + stair["dimensions"]["width"]
                    for floor in (lower, upper):
                        host_id = stair["room_ids_by_level"][str(floor["level"])]
                        host = next(room for room in floor["rooms"] if room["id"] == host_id)
                        wall_edge = host["position"]["x"] + host["dimensions"]["width"]
                        self.assertAlmostEqual(.20, wall_edge - stair_edge, places=2)
                types = {room["type"] for room in design["rooms"]}
                self.assertTrue({"living_room", "kitchen", "bedroom", "bathroom", "hallway"} <= types)
                self.assertNotIn("stair_lobby", types)
                self.assertNotIn("dining_room", types)
                for floor in (lower, upper):
                    self.assertTrue(all(room["width"] * room["length"] < 35 for room in floor["rooms"]))
                _, report = validate_and_repair_design(design)
                self.assertEqual([], report["critical_errors"])

    def test_integrated_first_flight_starts_at_the_wall(self):
        from utils.layout_engine import ArchitecturalLayoutEngine

        rooms = [[{"id": f"living_{level}", "type": "living_room", "position": {"x": .73, "y": 1},
                   "dimensions": {"width": 8.37, "depth": 7}}] for level in (0, 1)]
        engine = ArchitecturalLayoutEngine(unit="meters")
        wall_stair = engine._find_aligned_stair_core(rooms, .73, 1, 8.37, 7, 3,
                                                   placement="integrated", prefer_wall=True)
        wall_gap = 9.10 - wall_stair["position"]["x"] - wall_stair["dimensions"]["width"]
        self.assertAlmostEqual(.20, wall_gap, places=2)
        self.assertEqual("right", wall_stair["start_side"])

        # The upper hall can be offset over the lower host. If it leaves the
        # opposite wall unavailable, put the first flight by the left wall.
        rooms[1][0]["dimensions"]["width"] = 5.5
        left_stair = engine._find_aligned_stair_core(rooms, .73, 1, 8.37, 7, 3,
                                                   placement="integrated", prefer_wall=True)
        self.assertAlmostEqual(.93, left_stair["position"]["x"], places=2)
        self.assertEqual("left", left_stair["start_side"])

    def test_generated_dedicated_stair_leaves_a_side_passage_on_both_storeys(self):
        from utils.architectural_preflight import validate_and_repair_design
        from utils.gemini import generate_home_design
        from utils.wizard_constraints import build_wizard_layout_constraints

        brief = {
            "plot": {"width": 35, "length": 50, "unit": "ft", "floors": 2},
            "rooms": [{"type": kind, "count": count, "floor": level} for kind, count, level in (
                ("living_room", 1, 0), ("kitchen", 1, 0), ("dining_room", 1, 0),
                ("bedroom", 2, 1), ("bathroom", 1, 1),
            )],
        }
        design = generate_home_design(
            "Design a modern house on a 35 x 50 ft north-facing plot with two floors.",
            layout_constraints=build_wizard_layout_constraints(brief),
        )
        _, report = validate_and_repair_design(design)
        self.assertFalse(report["critical_errors"], report["critical_errors"])
        lower, upper = design["floors"]
        stair, = lower["stairs"]
        opening, = upper["stair_openings"]
        self.assertEqual("dedicated", stair["placement"])
        self.assertEqual("y", stair.get("run_axis", "y"))
        clear_widths = []
        for floor, obstruction in ((lower, stair), (upper, opening)):
            host_id = stair["room_ids_by_level"][str(floor["level"])]
            lobby = next(room for room in floor["rooms"] if room["id"] == host_id)
            room_x = lobby["position"]["x"]
            stair_x = obstruction["position"]["x"]
            edge_allowance = .145 if floor["level"] else .10
            left_gap = stair_x - room_x - edge_allowance
            right_gap = room_x + lobby["dimensions"]["width"] - stair_x - obstruction["dimensions"]["width"] - edge_allowance
            clear_widths.append((left_gap, right_gap))
        self.assertGreaterEqual(max(min(side) for side in zip(*clear_widths)) + .001, .90, clear_widths)

    def test_prompt_generation_places_flights_and_keeps_approaches_clear(self):
        from utils.gemini import generate_home_design

        brief = (
            "Design a house on a 20 x 23 m south-facing plot, with 2 floors total. "
            "Rooms: one living room on ground floor, one kitchen on ground floor, "
            "one bathroom on ground floor, one living room on first floor, "
            "two bedrooms on first floor, one bathroom on first floor. Architectural style: modern."
        )
        cases = (
            ("", "dedicated", "u_shaped"),
            (" INTEGRATED DOUBLE-FLIGHT STAIRS.", "integrated", "u_shaped"),
            (" Integrated single stair.", "integrated", "straight"),
            (" DEDICATED SINGLE-FLIGHT STAIRS.", "dedicated", "straight"),
            (" SEPARATE DOUBLE STAIRS.", "dedicated", "u_shaped"),
            (" Dedicated L-shaped staircase.", "dedicated", "l_shaped"),
        )
        for instruction, placement, stair_type in cases:
            with self.subTest(instruction=instruction):
                design = generate_home_design(brief + instruction)
                lower, upper = design["floors"]
                stair, = lower["stairs"]
                opening, = upper["stair_openings"]
                self.assertEqual(placement, stair["placement"])
                self.assertEqual(stair_type, stair["type"])
                self.assertEqual(stair["id"], opening["serves_stair_id"])
                self.assertEqual([], upper["stairs"])
                self.assertEqual([], validate(design))
                self.assertGreaterEqual(stair["landing_depth"], stair["clear_width"])
                for floor in (lower, upper):
                    host_id = stair["room_ids_by_level"][str(floor["level"])]
                    host = next(room for room in floor["rooms"] if room["id"] == host_id)
                    self.assertEqual(placement == "dedicated", host["type"] == "stair_lobby")
                    self.assertEqual(placement == "dedicated", any(
                        room["type"] == "stair_lobby" for room in floor["rooms"]
                    ))
                bottom = stair_approach_box(stair)
                top = stair_approach_box(stair, upper=True)
                if stair_type == "u_shaped":
                    self.assertEqual(bottom, top)
                    self.assertGreaterEqual(bottom[3] - bottom[1] + 1e-6, stair["clear_width"])
                if stair_type == "straight":
                    self.assertLess(bottom[3], top[1])

    def test_storey_count_and_stair_preferences_are_independent(self):
        from utils.gemini import generate_home_design
        from utils.gemini_prompt import infer_layout_constraints

        constraints = infer_layout_constraints("DESIGN A DOUBLE STOREY HOME")
        self.assertEqual(2, constraints["floors_count"])
        self.assertNotIn("stair_type", constraints)
        self.assertNotIn("stair_placement", constraints)
        design = generate_home_design("DESIGN A SINGLE STORY HOME")
        self.assertEqual(1, len(design["floors"]))
        self.assertEqual([], design["floors"][0]["stairs"])
        self.assertEqual([], design["floors"][0]["stair_openings"])

        specified = infer_layout_constraints(
            "Design a two-storey home. STAIRCASE PREFERENCE: INTEGRATED. STAIR TYPE: DOUBLE FLIGHT."
        )
        self.assertEqual("integrated", specified["stair_placement"])
        self.assertEqual("u_shaped", specified["stair_type"])

    def test_intermediate_floor_keeps_both_straight_stair_approaches_clear(self):
        from utils.gemini import generate_home_design

        design = generate_home_design(
            "Design a house on a 20 x 23 m south-facing plot, with 3 floors total. "
            "Rooms: one living room on ground floor, one kitchen on ground floor, "
            "one living room on first floor, two bedrooms on first floor, "
            "one living room on second floor, one bathroom on second floor. "
            "Architectural style: modern. Integrated single-flight stairs."
        )
        lower, middle, upper = design["floors"]
        self.assertEqual(lower["stairs"][0]["id"], middle["stair_openings"][0]["serves_stair_id"])
        self.assertEqual(middle["stairs"][0]["id"], upper["stair_openings"][0]["serves_stair_id"])
        self.assertEqual([], upper["stairs"])
        self.assertEqual([], validate(design))

    def test_minimum_footprints_meet_tread_landing_and_riser_targets(self):
        for kind in ("u_shaped", "l_shaped", "straight"):
            with self.subTest(kind=kind):
                minimum = minimum_stair_dimensions(kind, rise=3, clear_width=1)
                metrics = stair_metrics({"type": kind, "dimensions": minimum, **minimum}, rise=3)
                self.assertEqual([], metrics["errors"])
                self.assertAlmostEqual(.25, metrics["tread_depth"])
                self.assertLessEqual(metrics["riser_height"], .19)
        self.assertEqual(24, default_risers(4.2))
        self.assertEqual(18, default_risers(3))

    def test_short_run_cannot_be_hidden_by_claimed_tread_or_step_count(self):
        stair = two_storey_fixture()["floors"][0]["stairs"][0]
        stair["dimensions"]["depth"] = 2.8
        stair["tread"] = .3
        self.assertTrue(any("run too short" in error for error in stair_metrics(stair)["errors"]))
        stair["steps"] = stair["risers"] = 8
        errors = stair_metrics(stair)["errors"]
        self.assertTrue(any("at least 16" in error for error in errors))
        self.assertTrue(any("run too short" in error for error in errors))

    def test_reported_width_does_not_override_actual_flight_width(self):
        stair = two_storey_fixture()["floors"][0]["stairs"][0]
        stair["dimensions"]["width"] = 1.8
        self.assertTrue(any("narrower than 0.90" in error for error in stair_metrics(stair)["errors"]))
        stair["dimensions"]["width"] = 2.2
        stair["landing_depth"] = .9
        self.assertTrue(any("landing" in error for error in stair_metrics(stair)["errors"]))

    def test_actual_floor_rise_requires_enough_risers(self):
        stair = two_storey_fixture()["floors"][0]["stairs"][0]
        self.assertTrue(any("0.19" in error for error in stair_metrics(stair, rise=4.2)["errors"]))

    def test_explicit_stair_parameters_require_finite_numbers(self):
        for field in ("clear_width", "landing_depth", "rotation", "access_depth"):
            for value in ("bad", "NaN", "Infinity", float("nan"), float("inf"), -float("inf")):
                with self.subTest(field=field, value=value):
                    stair = two_storey_fixture()["floors"][0]["stairs"][0]
                    stair[field] = value
                    self.assertTrue(any(f"invalid {field}" in error for error in stair_metrics(stair)["errors"]))
            for value in (None, "0" if field == "rotation" else "1.0"):
                with self.subTest(field=field, valid_value=value):
                    stair = two_storey_fixture()["floors"][0]["stairs"][0]
                    stair[field] = value
                    if field == "clear_width" and value is None:
                        stair["landing_depth"] = stair["access_depth"] = 1.1
                    self.assertEqual([], stair_metrics(stair)["errors"])
        stair = two_storey_fixture()["floors"][0]["stairs"][0]
        stair["access_depth"] = ".8"
        self.assertTrue(any("clear floor access" in error for error in stair_metrics(stair)["errors"]))

    def test_valid_top_floor_opening_does_not_need_an_upward_stair(self):
        design = two_storey_fixture()
        self.assertEqual([], validate(design))
        validator = ArchitecturalValidator(design)
        validator._check_staircase_alignment()
        self.assertEqual([], validator.errors)

    def test_preflight_rejects_short_stair_and_private_upper_access(self):
        design = two_storey_fixture()
        design["floors"][0]["stairs"][0]["dimensions"]["depth"] = 2.8
        self.assertTrue(any("run too short" in error for error in validate(design)))
        design = two_storey_fixture()
        design["floors"][1]["rooms"][0]["type"] = "bedroom"
        self.assertTrue(any("private or service room" in error for error in validate(design)))

    def test_void_and_approach_furniture_block_without_stair_core_metadata(self):
        for point, expected in (((1.2, 2), "stair opening"), ((1.2, .6), "upper approach")):
            with self.subTest(point=point):
                design = two_storey_fixture()
                design["floors"][1]["furniture"].append({"id": "sofa", "position": {"x": point[0], "y": point[1]},
                                                         "dimensions": {"width": .5, "depth": .5, "height": .5}})
                self.assertTrue(any(expected in error.lower() for error in validate(design)))

    def test_door_swing_and_full_wall_segment_are_checked(self):
        design = two_storey_fixture()
        design["floors"][0]["doors"].append({"id": "door", "position": {"x": 1.4, "y": 1.2},
                                             "width": .9, "wall_side": "south"})
        self.assertTrue(any("swings into stair" in error.lower() for error in validate(design)))
        design = two_storey_fixture()
        design["floors"][1]["walls"].append({"id": "crossing", "start": {"x": -10, "y": 2}, "end": {"x": 1, "y": 2}})
        self.assertTrue(any("Wall 'crossing'" in error for error in validate(design)))

    def test_door_approach_is_reserved_even_when_door_swings_away(self):
        design = two_storey_fixture()
        stair = design["floors"][0]["stairs"][0]
        stair["position"]["y"] = 3
        design["floors"][1]["stair_openings"][0]["position"]["y"] = 3
        door = {"id": "north_door", "position": {"x": 1.5, "y": 7}, "width": .9,
                "wall_side": "north", "swing_direction": "outward", "room_id": "lobby_0"}
        design["floors"][0]["doors"].append(door)
        errors = validate(design)
        self.assertTrue(any("blocks the approach to door 'north_door'" in error for error in errors))
        self.assertFalse(any("swings into" in error for error in errors))

    def test_clear_side_door_does_not_need_furniture_comfort_margin(self):
        design = two_storey_fixture()
        # The door aperture ends at y=1.10, clear of the stair beginning at
        # y=1.20. Its optional 0.35 m furniture side margin would overlap.
        design["floors"][0]["doors"].append({"id": "side_door", "position": {"x": 0, "y": .65},
                                             "width": .9, "wall_side": "west", "swing_direction": "outward",
                                             "room_id": "lobby_0"})
        self.assertEqual([], validate(design))

    def test_upper_door_approach_is_checked_on_both_sides_of_shared_wall(self):
        design = two_storey_fixture()
        upper = design["floors"][1]
        upper["rooms"][0]["dimensions"]["depth"] = 5
        upper["rooms"].append({"id": "bedroom", "type": "bedroom", "position": {"x": 0, "y": 5, "z": 3},
                               "dimensions": {"width": 4, "depth": 3, "height": 3}})
        upper["doors"].append({"id": "shared_door", "position": {"x": 1.5, "y": 5, "z": 3}, "width": .9,
                               "wall_side": "south", "room_id": "bedroom", "connected_room_id": "lobby_1"})
        errors = validate(design)
        self.assertTrue(any("Stair opening 'void_1' blocks the approach to door 'shared_door'" in error for error in errors))
        self.assertFalse(any("swings into" in error for error in errors))

    def test_void_approach_uses_source_type_and_declared_access_depth(self):
        opening = {"type": "stair_void", "source_stair_type": "straight", "position": {"x": 1, "y": 2},
                   "dimensions": {"width": 1.2, "depth": 6, "height": .2}, "clear_width": 1.1, "access_depth": 1.5}
        self.assertEqual((1, 8, 2.2, 9.5), stair_approach_box(opening, upper=True))
        opening["source_stair_type"] = "l_shaped"
        self.assertEqual((2.2, 6.9, 3.7, 8), stair_approach_box(opening, upper=True))

    def test_missing_or_shifted_opening_is_rejected(self):
        design = two_storey_fixture()
        design["floors"][1]["stair_openings"][0]["position"]["x"] += .1
        self.assertTrue(any("not aligned" in error for error in validate(design)))
        design["floors"][1]["stair_openings"] = []
        self.assertTrue(any("no slab opening" in error for error in validate(design)))

    def test_generation_rejects_schema_valid_json_with_an_unsafe_stair(self):
        from utils.architectural_preflight import validate_and_repair_design
        from utils.gemini_normalization import _validate_home_design_schema
        from utils.layout_engine import ArchitecturalLayoutEngine

        design = ArchitecturalLayoutEngine(unit="meters").generate_layout({
            "plot": {"width": 18, "depth": 24}, "floors": 2,
            "rooms": [{"type": "living_room", "floor": 0},
                      {"type": "kitchen", "floor": 0},
                      {"type": "bedroom", "floor": 1}],
        })
        design, report = validate_and_repair_design(design)
        self.assertEqual([], report["critical_errors"])
        self.assertTrue(_validate_home_design_schema(design)[0])
        design["floors"][0]["stairs"][0]["dimensions"]["depth"] = 2.0
        design, report = validate_and_repair_design(design)
        valid, errors = _validate_home_design_schema(design)
        self.assertFalse(valid)
        self.assertTrue(any("run too short" in message for message in errors))

    def test_blender_honors_explicit_landing_instead_of_clamping_it(self):
        class Object(dict):
            def __init__(self):
                self.data = types.SimpleNamespace(materials=[])
                self.rotation_euler = [0, 0, 0]

        objects = []
        context = types.SimpleNamespace(active_object=None)

        def add_cube(**kwargs):
            obj = Object()
            obj.location = kwargs.get("location")
            context.active_object = obj
            objects.append(obj)

        runtime = types.ModuleType("generate_house_runtime")
        runtime.bpy = types.SimpleNamespace(context=context, ops=types.SimpleNamespace(mesh=types.SimpleNamespace(primitive_cube_add=add_cube)))
        for name in ("BLENDER_ROOT", "SCRIPT_DIR", "export_glb", "import_asset", "mathutils", "place_furniture"):
            setattr(runtime, name, None)
        materials = types.ModuleType("generate_house_materials")
        materials.apply_box_uv_mapping = None
        materials.apply_ceiling_finish = lambda *args: None
        materials.create_pbr_material = lambda *args: None
        materials.charcoal_stair_rail_material = lambda: None
        opening_models = types.ModuleType("generate_house_opening_models")
        opening_models._try_import_gate_model = None
        script = Path(__file__).resolve().parents[2] / "blender/scripts/generate_house_vertical.py"
        spec = importlib.util.spec_from_file_location("stair_renderer_under_test", script)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {"generate_house_runtime": runtime, "generate_house_materials": materials,
                                      "generate_house_opening_models": opening_models}):
            spec.loader.exec_module(module)
        stair = copy.deepcopy(two_storey_fixture()["floors"][0]["stairs"][0])
        stair["dimensions"]["depth"] = 3.8
        stair["landing_depth"] = 1.4
        created = module.build_staircase(stair, 0, 3)
        landing = next(obj for obj in created if obj.get("archgen_stair_component") == "landing")
        treads = [obj for obj in created if obj.get("archgen_stair_component") == "tread"]
        self.assertEqual(18, len(treads))
        self.assertAlmostEqual(1.4, landing.scale[1])
        self.assertAlmostEqual(stair_metrics(stair)["tread_depth"] + .025, treads[0].scale[1])
        across = {**stair, "run_axis": "x", "dimensions": {"width": 3.8, "depth": 2.2, "height": 3}}
        turned = module.build_staircase(across, 0, 3)
        self.assertEqual(len(created), len(turned))
        sx, sy = stair["position"]["x"], stair["position"]["y"]
        for original, rotated in zip(created, turned):
            self.assertAlmostEqual(sx + 3.8 - (original.location[1] - sy), rotated.location[0])
            self.assertAlmostEqual(sy + original.location[0] - sx, rotated.location[1])
            self.assertAlmostEqual(original.location[2], rotated.location[2])
            self.assertAlmostEqual(math.pi / 2, rotated.rotation_euler[2])


if __name__ == "__main__":
    unittest.main()
