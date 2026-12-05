"""Regression coverage for prose requests with floor-specific room lists."""

import os
import sys
import unittest
from collections import Counter


BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils.floor_room_program import parse_floor_room_counts
from utils.gemini_prompt import build_generation_prompt, infer_layout_constraints
from utils.architectural_preflight import validate_and_repair_design
from utils.layout_engine import ArchitecturalLayoutEngine


DOUBLE_STOREY_PROMPT = """Design a modern double storey home on a 25 \u00d7 40 ft plot, with the entrance facing north.

Ground floor: a living room, compact dining area, kitchen, 1 shared bathroom, and a small guest bedroom.

First floor: 2 bedrooms, 1 shared bathroom, a small family lounge, and a front balcony.

Include a compact U-shaped staircase with a landing and at least 3 ft clear width. Align the staircase and its opening between floors, provide clear access on both levels, and keep furniture away from the stairs. Align bathrooms vertically where practical.

Use practical room sizes, minimal corridors, exterior windows, and appropriately scaled furniture. Ensure every room is accessible without passing through another bedroom. Avoid overlapping rooms, furniture, and door swings."""

SOUTH_25X40_PROMPT = """Design a compact two-storey house on a 25 \u00d7 40 ft plot with a south-facing entrance and flat parapet roof. The available ground-floor building depth is 8.54 m, so the layout must fit within that limit.

Ground floor must contain only three spaces:
1. South-facing entry connected directly to a compact living room.
2. Compact open kitchen connected to the living room; do not create a separate dining room.
3. Dedicated stair lobby beside the living room, with clear walking space at both the lower and upper ends of the stairs.

Do not use a bathroom, storage room, bedroom, or kitchen as a passage. Arrange the living room, kitchen, and stair lobby side-by-side or in an L-shaped layout rather than stacking them in one deep sequence.

First floor must contain one bedroom, one shared bathroom accessed directly from the stair landing, and a clear unobstructed landing. Do not add extra bedrooms, ensuites, storage rooms, dining rooms, or unnamed spaces.

Set the first floor back from the south/front facade so part of the ground-floor flat roof is exposed above the entrance. Use realistic compact dimensions, practical door swings, exterior windows, no overlaps, and direct circulation to every room. If the layout cannot fit safely within the 8.54 m building depth, reject it and report the conflict instead of forcing an invalid plan."""


class PromptFloorProgramTests(unittest.TestCase):
    def test_compact_south_entry_keeps_program_and_exposes_front_roof_with_default_setbacks(self):
        from utils.gemini_normalization import _normalize_design

        constraints = infer_layout_constraints(SOUTH_25X40_PROMPT)
        self.assertEqual({0: {"living_room": 1, "kitchen": 1, "stair_lobby": 1},
                          1: {"bedroom": 1, "bathroom": 1}}, constraints["floor_room_counts"])
        self.assertNotIn("dining_room", constraints["room_counts"])
        self.assertEqual(0, constraints["attached_baths"])
        design = _normalize_design({"rooms": [{"type": "dining_room", "floor": 1}]}, SOUTH_25X40_PROMPT)
        self.assertEqual([], design["validation"]["critical_errors"])
        self.assertEqual([], design["validation"]["errors"])
        ground, upper = design["floors"]
        downstairs, upstairs = ({room["type"]: room for room in floor["rooms"]} for floor in (ground, upper))
        self.assertEqual({"stair_lobby", "living_room", "kitchen"}, set(downstairs))
        self.assertEqual({"stair_lobby", "bedroom", "bathroom"}, set(upstairs))
        self.assertTrue(any(door["type"] == "open_passage" for door in ground["doors"]))
        landing_id = upstairs["stair_lobby"]["id"]
        self.assertEqual(
            {frozenset((landing_id, upstairs[kind]["id"])) for kind in ("bedroom", "bathroom")},
            {frozenset(door["connected_room_ids"]) for door in upper["doors"]},
        )
        entrance = next(door for door in ground["doors"] if door["type"] == "main_entrance")
        self.assertEqual("south", entrance["wall_side"])
        self.assertAlmostEqual(upstairs["bedroom"]["position"]["y"] - entrance["position"]["y"], .80)
        self.assertEqual("parapet", design["roof"]["type"])
        entry_x, entry_y = (entrance["position"][axis] for axis in ("x", "y"))
        self.assertTrue(any(
            section["level"] == 0
            and section["position"]["x"] <= entry_x <= section["position"]["x"] + section["dimensions"]["width"]
            and section["position"]["y"] <= entry_y + .01 < section["position"]["y"] + section["dimensions"]["depth"]
            for section in design["architecture"]["roof_sections"]
        ))

    def test_inline_architectural_brief_preserves_plot_and_shared_room_program(self):
        from utils.gemini_prompt import infer_layout_constraints

        brief = (
            "Design a compact two-storey home. Plot Area: 25 \u00d7 40 ft. "
            "Ground Floor: - Living room. - Kitchen (combined with living and dining functions). "
            "- Dedicated stair lobby. First Floor: - One bedroom (ensuites omitted). "
            "- One shared bathroom. - Clear stair landing."
        )
        constraints = infer_layout_constraints(brief)
        self.assertEqual({"width": 7.62, "depth": 12.192}, constraints["plot"])
        self.assertEqual({0: {"living_room": 1, "kitchen": 1, "stair_lobby": 1},
                          1: {"bedroom": 1, "bathroom": 1}}, constraints["floor_room_counts"])
        self.assertNotIn("dining_room", constraints["room_counts"])
        self.assertEqual(0, constraints["attached_baths"])

    def test_generous_single_storey_plot_yields_full_baths_by_the_rear_bedrooms(self):
        prompt = (
            "Design a modern single-storey family home on a 16 m \u00d7 20 m plot with a south-facing road and a flat roof. "
            "Ground floor: 2 bedrooms, 2 bathrooms, 1 living room, 1 dining room, and 1 kitchen. "
            "Place the living and dining areas near the front entrance and the bedrooms toward the quieter rear. "
            "Use large windows for natural light, warm wood accents, and a covered entrance. "
            "Furnish each room at a practical scale and keep doorways and walkways clear."
        )
        seed = {"architecture": {"layout_strategy": "mixed"}, "site": {"road": {"side": "north"}}}
        design = ArchitecturalLayoutEngine(unit="meters").solve_or_refine_design(seed, prompt)
        design, report = validate_and_repair_design(design, generated_furniture=True)
        self.assertEqual([], report["critical_errors"])
        self.assertEqual("south", design["site"]["road"]["side"])
        floor, = design["floors"]
        baths = [room for room in floor["rooms"] if room["type"] == "bathroom"]
        self.assertEqual(2, len(baths))
        hall = next(room for room in floor["rooms"] if room["type"] == "hallway")
        self.assertGreaterEqual(hall["length"], 1.5)
        for bath in baths:
            self.assertGreaterEqual(min(bath["width"], bath["length"]), 2.35)
            self.assertGreater(bath["position"]["y"], hall["position"]["y"])
            fixtures = {item["category"] for item in floor["furniture"] if item["room_id"] == bath["id"]}
            self.assertTrue({"toilet", "sink", "shower"} <= fixtures)
            self.assertTrue(any({bath["id"], hall["id"]} <= set(door["connected_room_ids"]) for door in floor["doors"]))

    def test_area_brief_accepts_pasted_width_and_depth(self):
        from unittest.mock import patch
        from utils.gemini import generate_home_design

        brief = (
            "Architectural Brief\nProject Scope: Compact single-story home.\n"
            "Plot Area: 1,200 sq ft (assumed unit).\n"
            "Use an open-plan living, dining, and kitchen area and one shared bathroom."
        )
        for dimensions in (
            "30 ft wide × 40 ft deep",
            "Plot dimensions: **30 ft wide × 40 ft deep**, with the road along the 30 ft side.",
            "Assume a 30 ft × 40 ft rectangular plot for this concept.",
        ):
            with self.subTest(dimensions=dimensions):
                prompt = f"{brief}\n{dimensions}"
                constraints = infer_layout_constraints(prompt)
                self.assertFalse(constraints["plot_area_only"])
                self.assertEqual({"width": 9.144, "depth": 12.192}, constraints["plot"])
                with patch("utils.gemini._generate_gemini_text", side_effect=RuntimeError("provider reached")):
                    with self.assertRaisesRegex(RuntimeError, "provider reached"):
                        generate_home_design(prompt)

        room_only = infer_layout_constraints(f"{brief}\nBedroom: 10 ft wide × 12 ft deep.")
        self.assertTrue(room_only["plot_area_only"])
        self.assertNotIn("plot", room_only)

    def test_improve_area_only_prompt_preserves_area_and_leaves_dimensions_open(self):
        from utils.gemini import generate_home_design, improve_design_prompt

        brief = improve_design_prompt("design a single story in 1200 sq plot")
        self.assertEqual(1, brief.count("1200"))
        self.assertIn("1200 sq ft (assumed unit)", brief)
        self.assertIn("one open-plan living, dining, and kitchen area", brief)
        self.assertIn("Confirm the plot width, depth, road side, and setbacks", brief)
        self.assertNotIn("ensuite", brief)
        for prompt in ("design a single story in 1200 sq plot", brief):
            with self.assertRaisesRegex(ValueError, "Enter the plot width and depth"):
                generate_home_design(prompt)
        self.assertFalse(infer_layout_constraints(
            "Design a home on a plot of 1200 sq ft. The plot measures 30 ft x 40 ft."
        )["plot_area_only"])

    def test_vague_home_prompts_do_not_inherit_model_invented_ensuites(self):
        from utils.gemini_layout import _normalize_design

        room_types = ["living_room", "dining_room", "kitchen", "bedroom", "bedroom", "master_bathroom"]
        draft = {"house": {"floors": 1}, "rooms": [
            {"id": f"room_{i}", "type": kind} for i, kind in enumerate(room_types)
        ]}
        for prompt in ("Build a cozy family house", "Design a small modern home", "Create a bungalow for a couple"):
            with self.subTest(prompt=prompt):
                floor = _normalize_design(draft, prompt)["floors"][0]
                shared = {room["id"] for room in floor["rooms"] if room.get("access") == "shared"}
                bedrooms = {room["id"] for room in floor["rooms"] if "bedroom" in room["type"]}
                self.assertEqual(1, len(shared))
                for door in floor["doors"]:
                    pair = set(door["connected_rooms"])
                    self.assertFalse(pair & shared and pair & bedrooms)

    def test_short_single_storey_brief_has_a_shared_bathroom_off_the_hall(self):
        from utils.gemini import generate_home_design, improve_design_prompt

        prompt = "design a single story home"
        improved = improve_design_prompt(prompt)
        self.assertIn("assumed", improved)
        for brief in (prompt, improved):
            with self.subTest(brief=brief):
                design = generate_home_design(brief)
                self.assertEqual(1, len(design["floors"]))
                floor = design["floors"][0]
                bathrooms = [room for room in floor["rooms"] if "bathroom" in room["type"]]
                self.assertEqual(1, len(bathrooms))
                self.assertEqual("shared", bathrooms[0]["access"])
                bathroom_id = bathrooms[0]["id"]
                neighbors = [
                    neighbor for door in floor["doors"] if bathroom_id in door["connected_rooms"]
                    for neighbor in door["connected_rooms"] if neighbor != bathroom_id
                ]
                room_types = {room["id"]: room["type"] for room in floor["rooms"]}
                self.assertEqual(["hallway"], [room_types.get(neighbor) for neighbor in neighbors])

    def test_upper_projection_requires_prompt_intent_and_models_requested_columns(self):
        from utils.upper_floor_projection import projection_from_prompt

        engine = ArchitecturalLayoutEngine(unit="meters")
        program = [
            ("living_room", "dining_room", "kitchen", "home_office", "bathroom"),
            ("bedroom", "bedroom"),
        ]
        requirements = {
            "plot": {"width": 18, "depth": 20}, "floors": 2, "orientation": "south",
            "style": "brutalist", "layout_strategy": "l_shaped", "strict_room_program": True,
            "rooms": [{"id": f"projection_{level}_{i}", "type": kind, "floor": level}
                      for level, kinds in enumerate(program) for i, kind in enumerate(kinds)],
        }
        ordinary = engine.generate_layout(requirements)
        self.assertEqual([], ordinary["architecture"]["floors"][1]["projections"])
        self.assertIsNone(projection_from_prompt("Build an upper floor without any cantilever."))
        self.assertIsNone(projection_from_prompt("Provide a flat roof and a projecting entrance canopy."))
        self.assertIsNone(projection_from_prompt("Use a cantilevered canopy over the entrance."))

        for phrase, reach, parts in (
            ("Use a small cantilever.", .45, []),
            ("Use a 1.2 m upper-floor projection on columns.", 1.2, ["beam", "column", "column"]),
        ):
            with self.subTest(phrase=phrase):
                intent = projection_from_prompt(phrase)
                design, report = validate_and_repair_design(engine.generate_layout({
                    **requirements, "upper_projection": intent,
                }))
                self.assertEqual([], report["critical_errors"])
                architecture = design["architecture"]
                self.assertEqual(reach, architecture["upper_projection"]["reach"])
                self.assertTrue(any(abs(box["dimensions"]["depth"] - reach) < .02
                                    for box in architecture["floors"][1]["projections"]))
                self.assertEqual(parts, sorted(s["kind"] for s in architecture["projection_supports"]))

        # A CAD move that places the bedroom past the lower footprint must
        # fail preflight even on the fallback layout strategy.
        upper_bed = next(r for r in ordinary["floors"][1]["rooms"] if r["type"] == "bedroom")
        upper_bed["position"]["x"] = 14.5
        ordinary["architecture"]["layout_strategy"] = "existing"
        _, report = validate_and_repair_design(ordinary)
        self.assertTrue(any("unsupported projection" in error for error in report["critical_errors"]))

    def test_room_sizes_and_upper_circulation_on_a_large_two_storey_plot(self):
        engine = ArchitecturalLayoutEngine(unit="meters")
        program = [
            ("living_room", "dining_room", "kitchen", "home_office", "bathroom"),
            ("bedroom", "bedroom"),
        ]
        requirements = {
            "plot": {"width": 18, "depth": 20}, "floors": 2, "orientation": "south",
            "strict_room_program": True,
            "rooms": [{"id": f"room_{level}_{i}", "type": kind, "floor": level}
                      for level, kinds in enumerate(program) for i, kind in enumerate(kinds)],
        }
        design, report = validate_and_repair_design(engine.generate_layout(requirements))
        self.assertFalse(report["critical_errors"], report["critical_errors"])
        lower, upper = design["floors"]
        bathroom = next(room for room in lower["rooms"] if room["type"] == "bathroom")
        self.assertLessEqual(bathroom["width"] * bathroom["length"], 7)
        stairs = lower["stairs"][0]
        self.assertGreaterEqual(stairs["access_depth"], 1.35)
        entry = next(door for door in lower["doors"] if door["type"] == "main_entrance")
        self.assertLess(abs(entry["position"]["x"] - stairs["position"]["x"]), 3.5)
        hall = next(room for room in upper["rooms"] if room["type"] == "hallway")
        bedrooms = sorted((r for r in upper["rooms"] if r["type"] == "bedroom"), key=lambda r: r["position"]["x"])
        self.assertAlmostEqual(bedrooms[0]["position"]["x"]+bedrooms[0]["width"], bedrooms[1]["position"]["x"])
        for bedroom in bedrooms:
            self.assertLessEqual(bedroom["width"] * bedroom["length"], 22)
            self.assertTrue(any({hall["id"], bedroom["id"]}.issubset(door["connected_room_ids"])
                                for door in upper["doors"]))
        constraints = infer_layout_constraints("Use a 4 x 4 m bathroom on an 18 x 20 m plot.")
        explicit = engine.generate_layout({**requirements, "room_dimensions": constraints["room_dimensions"]})
        sized = next(room for room in explicit["rooms"] if room["type"] == "bathroom")
        self.assertEqual((4, 4), (sized["width"], sized["length"]))

    def test_double_storey_request_retains_plot_orientation_and_all_rooms(self):
        constraints = infer_layout_constraints(DOUBLE_STOREY_PROMPT)
        self.assertEqual({"width": 7.62, "depth": 12.192}, constraints["plot"])
        self.assertEqual("north", constraints["orientation"])
        self.assertEqual(2, constraints["floors_count"])
        self.assertTrue(constraints["floors_explicit"])
        self.assertTrue(constraints["replace_room_program"])
        self.assertEqual({
            0: {"living_room": 1, "dining_room": 1, "kitchen": 1, "bathroom": 1, "bedroom": 1},
            1: {"bedroom": 2, "bathroom": 1, "living_room": 1, "balcony": 1},
        }, constraints["floor_room_counts"])
        self.assertEqual({
            "bedroom": 3, "bathroom": 2, "kitchen": 1,
            "living_room": 2, "dining_room": 1, "balcony": 1,
        }, constraints["room_counts"])
        self.assertEqual(0, constraints["attached_baths"])
        generated_prompt = build_generation_prompt(DOUBLE_STOREY_PROMPT)
        self.assertIn("STRICT PER-FLOOR PROGRAM:", generated_prompt)
        self.assertIn("first floor: 2 bedroom", generated_prompt)

    def test_legacy_floor_assignment_clauses_remain_supported(self):
        self.assertEqual({0: {"bedroom": 1}, 1: {"bedroom": 2}},
                         parse_floor_room_counts("1 bedroom on ground floor and 2 on first floor"))

    def test_floor_list_does_not_count_following_privacy_instructions(self):
        prompt = "Ground floor: a kitchen and a bathroom. Keep access independent of another bedroom."
        self.assertEqual({0: {"kitchen": 1, "bathroom": 1}}, parse_floor_room_counts(prompt))

    def test_explicit_sizes_do_not_override_plot_with_room_dimensions(self):
        prompt = "Design a home on a 25 ft x 40 ft plot, north-facing entrance. A bedroom is 3 x 4 m."
        constraints = infer_layout_constraints(prompt)
        self.assertEqual({"width": 7.62, "depth": 12.192}, constraints["plot"])
        self.assertEqual("north", constraints["orientation"])

    def test_room_dimensions_alone_are_not_assumed_to_be_the_plot(self):
        constraints = infer_layout_constraints("Design a 3 x 4 m bedroom with a west window.")
        self.assertNotIn("plot", constraints)
        self.assertNotIn("orientation", constraints)

    def test_nearby_room_size_cannot_replace_the_explicit_plot(self):
        constraints = infer_layout_constraints("A 3 x 4 m bedroom on a 25 x 40 ft plot, entrance facing east.")
        self.assertEqual({"width": 7.62, "depth": 12.192}, constraints["plot"])
        self.assertEqual("east", constraints["orientation"])

    def test_compact_plot_keeps_program_setbacks_and_shared_stair_access(self):
        # Simulate an LLM response with its former oversized plot and one-floor
        # default. The actual instruction must still constrain the solver.
        seed = {
            "style": "modern", "site": {"plot": {"width": 30, "depth": 40}},
            "house": {"floors": 1}, "rooms": [{"id": "unsolicited_ensuite", "type": "bathroom",
                 "access": "ensuite_only", "ensuite_for_room_id": "missing_owner"},
                 {"id": "aaa_public", "type": "living_room"}, {"id": "zzz_guest", "type": "bedroom"}],
        }
        engine = ArchitecturalLayoutEngine(unit="meters")
        design = engine.solve_or_refine_design(seed, DOUBLE_STOREY_PROMPT)
        design, report = validate_and_repair_design(design)
        self.assertEqual([], report["critical_errors"], report)
        self.assertEqual({"width": 7.62, "depth": 12.19}, design["site"]["plot"])
        self.assertEqual({"front": 2.19, "back": 1.46, "left": .76, "right": .76}, design["site"]["setbacks"])
        self.assertEqual(8.54, design["building"]["depth"])
        self.assertEqual(2, len(design["floors"]))
        expected = infer_layout_constraints(DOUBLE_STOREY_PROMPT)["floor_room_counts"]
        for level, floor in enumerate(design["floors"]):
            rooms = {r["id"]: r for r in floor["rooms"]}
            self.assertEqual(expected[level], dict(Counter(r["type"] for r in rooms.values() if r["type"] != "stair_lobby")))
            self.assertFalse(any(r["type"] in {"hallway", "corridor"} for r in rooms.values()))
            graph = {rid: set() for rid in rooms}
            for door in floor["doors"]:
                ids = [rid for rid in door["connected_room_ids"] if rid in rooms]
                for rid in ids:
                    graph[rid].update(other for other in ids if other != rid)
            start = (next(d["room_id"] for d in floor["doors"] if d["type"] == "main_entrance") if level == 0
                     else next(r["id"] for r in rooms.values() if r["type"] == "stair_lobby"))
            reached, pending = {start}, [start]
            while pending:
                for rid in graph[pending.pop()] - reached:
                    reached.add(rid)
                    if not any(token in rooms[rid]["type"] for token in ("bed", "bath")):
                        pending.append(rid)
            self.assertEqual(set(rooms), reached, "Private rooms must not become passages")
        baths = [next(r for r in f["rooms"] if r["type"] == "bathroom") for f in design["floors"]]
        self.assertTrue(all(bath["access"] == "shared" and not bath.get("ensuite_for_room_id") for bath in baths))
        self.assertEqual(baths[0]["dimensions"], baths[1]["dimensions"])
        self.assertEqual(baths[0]["position"]["x"], baths[1]["position"]["x"])
        self.assertEqual(baths[0]["position"]["y"], baths[1]["position"]["y"])
        balcony = next(r for r in design["floors"][1]["rooms"] if r["type"] == "balcony")
        self.assertAlmostEqual(12.19-1.46, balcony["position"]["y"]+balcony["dimensions"]["depth"])
        self.assertTrue(balcony["open_air"])
        guards = [w for w in design["floors"][1]["walls"] if w.get("role") == "balcony_guard"]
        self.assertTrue(guards)
        self.assertTrue(all(w["height"] == 1.10 for w in guards))
        self.assertFalse(any(w["room_id"] == balcony["id"] for w in design["floors"][1]["windows"]))
        stair = design["floors"][0]["stairs"][0]
        from utils.stair_geometry import stair_metrics
        self.assertEqual("x", stair["run_axis"])
        self.assertEqual([], stair_metrics(stair)["errors"])
        self.assertGreaterEqual(stair_metrics(stair)["tread_depth"], .25)
        self.assertGreaterEqual(stair["clear_width"], 3*.3048)
        opening = design["floors"][1]["stair_openings"][0]
        self.assertEqual("x", opening["run_axis"])
        self.assertEqual(stair["position"]["x"], opening["position"]["x"])
        self.assertEqual(stair["position"]["y"], opening["position"]["y"])

    def test_compact_planner_does_not_reduce_explicit_setbacks_to_force_a_fit(self):
        constraints = infer_layout_constraints(DOUBLE_STOREY_PROMPT)
        constraints["setbacks"] = {"front": 3.5, "back": 2.5, "left": .76, "right": .76}
        with self.assertRaisesRegex(ValueError, "only 6.19 m is available"):
            ArchitecturalLayoutEngine(unit="meters").solve_or_refine_design(
                {"style": "modern", "rooms": []}, DOUBLE_STOREY_PROMPT, constraints_override=constraints)

    def test_larger_plot_solves_the_same_complete_floor_program(self):
        prompt = DOUBLE_STOREY_PROMPT.replace("25 \u00d7 40 ft", "40 x 60 ft")
        engine = ArchitecturalLayoutEngine(unit="meters")
        design = engine.solve_or_refine_design({"style": "modern", "rooms": []}, prompt)
        design, report = validate_and_repair_design(design, repair=True)
        self.assertEqual([], report["critical_errors"], report)
        self.assertEqual({"width": 12.19, "depth": 18.29}, design["site"]["plot"])
        self.assertEqual("north", design["site"]["road"]["side"])
        main_door = next(door for door in design["floors"][0]["doors"] if door["type"] == "main_entrance")
        self.assertEqual("north", main_door["wall_side"])
        self.assertEqual(2, len(design["floors"]))
        expected = infer_layout_constraints(prompt)["floor_room_counts"]
        for level, floor in enumerate(design["floors"]):
            self.assertEqual(expected[level], dict(Counter(
                room["type"] for room in floor["rooms"] if room["type"] not in {"stair_lobby", "hallway"}
            )))
            rooms = {room["id"]: room for room in floor["rooms"]}
            graph = {room_id: set() for room_id in rooms}
            for door in floor["doors"]:
                pair = [room_id for room_id in door.get("connected_room_ids", []) if room_id in rooms]
                for room_id in pair:
                    graph[room_id].update(value for value in pair if value != room_id)
            start = (next(door["room_id"] for door in floor["doors"] if door["type"] == "main_entrance")
                     if level == 0 else next(room["id"] for room in floor["rooms"] if room["type"] == "stair_lobby"))
            reached, pending = {start}, [start]
            while pending:
                for neighbor in graph[pending.pop()] - reached:
                    reached.add(neighbor)
                    if not any(token in rooms[neighbor]["type"] for token in ("bed", "bath")):
                        pending.append(neighbor)
            self.assertEqual(set(rooms), reached, "A room requires passage through another bedroom or bathroom")
        stair = design["floors"][0]["stairs"][0]
        opening = design["floors"][1]["stair_openings"][0]
        self.assertEqual(stair["id"], opening["serves_stair_id"])
        self.assertEqual(stair["position"]["x"], opening["position"]["x"])
        self.assertEqual(stair["position"]["y"], opening["position"]["y"])

    def test_actual_entrance_gate_driveway_and_path_follow_each_frontage(self):
        for side in ("north", "south", "east", "west"):
            with self.subTest(side=side):
                design = ArchitecturalLayoutEngine(unit="meters").generate_layout({
                    "plot": {"width": 12, "depth": 16}, "floors": 1,
                    "orientation": side, "strict_room_program": True,
                    "rooms": [{"id": "living", "type": "living_room"}],
                })
                design, report = validate_and_repair_design(design, repair=True)
                self.assertEqual([], report["critical_errors"], report)
                door = next(door for door in design["doors"] if door["type"] == "main_entrance")
                self.assertEqual(side, door["wall_side"])
                gate = design["exterior"]["gate"]
                vertical = side in {"east", "west"}
                boundary_axis = "x" if vertical else "y"
                along_axis = "y" if vertical else "x"
                boundary = 12 if side == "east" else 16 if side == "north" else 0
                self.assertEqual(boundary, gate["position"][boundary_axis])
                path = design["exterior"]["entrance_path"]
                self.assertEqual(boundary, path["start"][boundary_axis])
                self.assertAlmostEqual(gate["position"][along_axis] + gate["width"] / 2,
                                       path["start"][along_axis], places=2)
                for axis in ("x", "y"):
                    self.assertAlmostEqual(door["position"][axis], path["end"][axis], places=2)
                driveway = design["exterior"]["driveway"]
                outer_edge = driveway["position"][boundary_axis]
                if side in {"north", "east"}:
                    outer_edge += driveway["depth" if boundary_axis == "y" else "width"]
                self.assertAlmostEqual(boundary, outer_edge)

    def test_private_bedroom_is_not_used_as_north_entrance_for_a_home(self):
        engine = ArchitecturalLayoutEngine(unit="meters")
        rooms = [
            {"id": "living", "type": "living_room", "position": {"x": 0, "y": 0, "z": 0},
             "dimensions": {"width": 4, "depth": 4}},
            {"id": "bed", "type": "bedroom", "position": {"x": 0, "y": 4, "z": 0},
             "dimensions": {"width": 4, "depth": 4}},
        ]
        walls = engine._compute_floor_walls(rooms, .2, 0, 0, 4, 8)
        with self.assertRaisesRegex(ValueError, "no usable north-facing entrance"):
            engine._generate_doors(rooms, walls, True, entrance_side="north")


if __name__ == "__main__":
    unittest.main()
