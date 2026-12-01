"""Dense ensuite programs must retain private bathrooms and public access."""

import os
import sys
import unittest
from collections import Counter


BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from utils.architectural_preflight import validate_and_repair_design
from utils.architectural_schema_v3 import validate_schema_v3
from utils.gemini_prompt import infer_layout_constraints
from utils.layout_engine import ArchitecturalLayoutEngine


SIX_SUITE_PROMPT = """Design a practical double-storey house on a plot measuring 1,220 square yards in total area. Include exactly two floors: the ground floor and first floor.

Ground floor:
- 3 bedrooms, each with its own attached bathroom.
- 1 kitchen.
- 1 living room.
- A main entrance opening into the living room or a small public entrance area.

First floor:
- 3 bedrooms, each with its own attached bathroom.
- 1 kitchen.
- A staircase landing providing independent access to the bedrooms and kitchen.

The complete house must contain exactly 6 bedrooms, 6 attached bathrooms, 2 kitchens, and 1 living room.

Provide one internal staircase connecting both floors, accessible from common circulation space. Align the staircase and its opening between floors.

Each attached bathroom must open directly from its corresponding bedroom. Access to bedrooms and kitchens must not require passing through another bedroom.

Use practical room sizes, clear circulation paths, usable doors, and appropriately scaled furniture. Provide exterior windows for daylight and ventilation. Avoid overlapping rooms, furniture, stairs, and door swings. Keep the building within the plot boundaries."""


class EnsuiteCirculationTests(unittest.TestCase):
    def setUp(self):
        self.engine = ArchitecturalLayoutEngine(unit="meters")

    def house_requirements(self, plot):
        rooms = []
        for level in (0, 1):
            for index in range(3):
                bedroom_id = f"bed_{level}_{index}"
                bathroom_id = f"bath_{level}_{index}"
                rooms.extend([
                    {
                        "id": bedroom_id, "type": "bedroom", "floor": level,
                        "ensuite_id": bathroom_id,
                    },
                    {
                        "id": bathroom_id, "type": "bathroom", "floor": level,
                        "access": "ensuite_only", "ensuite_for_room_id": bedroom_id,
                    },
                ])
            rooms.append({"id": f"kitchen_{level}", "type": "kitchen", "floor": level})
        rooms.append({"id": "living", "type": "living_room", "floor": 0})
        return {
            "plot": {"width": plot[0], "depth": plot[1]},
            "floors": 2,
            "rooms": rooms,
            "strict_room_program": True,
        }

    def assert_private_bathrooms_and_public_access(self, design):
        for level, floor in enumerate(design["floors"]):
            rooms = {room["id"]: room for room in floor["rooms"]}
            requested = Counter(
                room["type"] for room in rooms.values()
                if room["type"] not in {"stair_lobby", "hallway", "corridor", "foyer"}
            )
            expected = {"bedroom": 3, "bathroom": 3, "kitchen": 1}
            if level == 0:
                expected["living_room"] = 1
            self.assertEqual(expected, dict(requested), f"floor {level}")

            graph = {room_id: set() for room_id in rooms}
            door_pairs = []
            for door in floor["doors"]:
                connected = [room_id for room_id in door["connected_room_ids"] if room_id in rooms]
                if len(connected) == 2:
                    first, second = connected
                    graph[first].add(second)
                    graph[second].add(first)
                    door_pairs.append({first, second})

            # A bedroom is a destination, with its own ensuite as its sole
            # private extension. It must never be the route to another room.
            if level == 0:
                entrance = next(door for door in floor["doors"] if door["type"] == "main_entrance")
                start = entrance["room_id"]
                self.assertIn(rooms[start]["type"], {"living_room", "foyer", "hallway", "corridor", "stair_lobby"})
            else:
                start = next(room_id for room_id, room in rooms.items() if room["type"] == "stair_lobby")

            reached, pending = {start}, [start]
            while pending:
                current = pending.pop()
                for neighbor in graph[current] - reached:
                    reached.add(neighbor)
                    room_type = rooms[neighbor]["type"]
                    if room_type not in {"bedroom", "bathroom", "storage_room"}:
                        pending.append(neighbor)

            bathrooms = [room for room in rooms.values() if room["type"] == "bathroom"]
            for bathroom in bathrooms:
                bathroom_id = bathroom["id"]
                owner_id = bathroom.get("ensuite_for_room_id")
                self.assertEqual("ensuite_only", bathroom.get("access"))
                self.assertIn(owner_id, rooms)
                self.assertEqual("bedroom", rooms[owner_id]["type"])
                self.assertEqual(bathroom_id, rooms[owner_id].get("ensuite_id"))
                self.assertEqual({owner_id}, graph[bathroom_id])
                self.assertEqual(1, door_pairs.count({bathroom_id, owner_id}))
                self.assertIn(owner_id, reached, "Bedroom must have public access")
                reached.add(bathroom_id)
            self.assertEqual(set(rooms), reached, f"floor {level} needs private rooms as passages")

    def assert_valid_house(self, plot, design=None):
        if design is None:
            design = self.engine.generate_layout(self.house_requirements(plot))
        self.assertEqual(2, len(design["floors"]))
        for axis, value in zip(("width", "depth"), plot):
            self.assertAlmostEqual(value, design["site"]["plot"][axis], delta=0.0051)
        valid, errors = validate_schema_v3(design)
        self.assertTrue(valid, errors)
        self.assert_private_bathrooms_and_public_access(design)

        canonical, report = validate_and_repair_design(design, repair=True)
        self.assertEqual([], report["critical_errors"], report)
        self.assert_private_bathrooms_and_public_access(canonical)

        ground, first = canonical["floors"]
        self.assertEqual(1, len(ground["stairs"]))
        self.assertEqual(1, len(first["stair_openings"]))
        self.assertEqual([], first["stairs"])
        stair, opening = ground["stairs"][0], first["stair_openings"][0]
        self.assertEqual(stair["id"], opening["serves_stair_id"])
        for axis in ("x", "y"):
            self.assertEqual(stair["position"][axis], opening["position"][axis])
        for dimension in ("width", "depth"):
            self.assertGreaterEqual(opening["dimensions"][dimension], stair["dimensions"][dimension])

    def test_1220_square_yard_house_keeps_all_six_private_suites_accessible(self):
        # Explicit aspect ratio supplied by the fixture: 100 x 109.8 ft. Area
        # alone cannot determine a unique plot width and depth.
        self.assert_valid_house((30.48, 33.46704))

    def test_three_suites_per_floor_keep_entrance_and_stair_approaches_clear(self):
        self.assert_valid_house((18.0, 24.0))

    def test_narrower_feasible_envelope_keeps_all_suites_publicly_accessible(self):
        self.assert_valid_house((14.0, 18.0))

    def assert_six_suite_prompt_inventory(self, prompt):
        constraints = infer_layout_constraints(prompt)
        self.assertEqual(2, constraints["floors_count"])
        self.assertTrue(constraints["floors_explicit"])
        self.assertEqual({
            0: {"bedroom": 3, "bathroom": 3, "kitchen": 1, "living_room": 1},
            1: {"bedroom": 3, "bathroom": 3, "kitchen": 1},
        }, constraints["floor_room_counts"])
        self.assertEqual(
            {"bedroom": 6, "bathroom": 6, "kitchen": 2, "living_room": 1},
            constraints["room_counts"],
        )
        self.assertEqual(6, constraints["attached_baths"])
        self.assertEqual({0: 3, 1: 3}, constraints["floor_attached_baths"])
        rooms = {room["id"]: room for room in constraints["requested_rooms"]}
        self.assertEqual(15, len(rooms))
        for room in rooms.values():
            if room["type"] != "bathroom":
                continue
            self.assertEqual("ensuite_only", room.get("access"))
            owner = rooms[room["ensuite_for_room_id"]]
            self.assertEqual("bedroom", owner["type"])
            self.assertEqual(room["floor"], owner["floor"])
            self.assertEqual(room["id"], owner["ensuite_id"])

    def test_multiline_prompt_preserves_exact_floor_program_and_all_private_baths(self):
        self.assert_six_suite_prompt_inventory(SIX_SUITE_PROMPT)
        # Plot area alone does not specify an aspect ratio. Keep width/depth
        # absent rather than silently inventing dimensions from the area.
        self.assertNotIn("plot", infer_layout_constraints(SIX_SUITE_PROMPT))

    def test_original_spelling_and_inline_floor_lists_preserve_the_same_program(self):
        self.assert_six_suite_prompt_inventory(
            "Design a double story house on a 1220 square yards plot.\n"
            "Ground floor contain 3 bed rooms with attached wahrooms, kitchen and living room.\n"
            "1st floor contains 3 bedrooms with attached washrooms and kitchen."
        )

    def test_shared_bathroom_is_additional_to_private_baths(self):
        constraints = infer_layout_constraints(
            "Ground floor: 3 bedrooms with attached bathrooms, 1 shared bathroom, kitchen and living room."
        )
        self.assertEqual(4, constraints["floor_room_counts"][0]["bathroom"])
        bathrooms = [room for room in constraints["requested_rooms"] if room["type"] == "bathroom"]
        self.assertEqual(3, sum(room.get("access") == "ensuite_only" for room in bathrooms))
        self.assertEqual(1, sum(room.get("access") == "shared" for room in bathrooms))

    def test_explicit_attached_bath_count_does_not_duplicate_implied_baths(self):
        constraints = infer_layout_constraints(
            "Ground floor: 3 bedrooms with attached bathrooms, 3 attached bathrooms, kitchen and living room."
        )
        self.assertEqual(3, constraints["floor_room_counts"][0]["bathroom"])
        self.assertEqual(3, constraints["attached_baths"])

    def test_room_requested_outside_floor_lists_is_not_dropped(self):
        constraints = infer_layout_constraints(SIX_SUITE_PROMPT + "\n\nInclude a garage.")
        rooms = {room["id"]: room for room in constraints["requested_rooms"]}
        self.assertEqual(16, len(rooms))
        garages = [room for room in rooms.values() if room["type"] == "garage"]
        self.assertEqual(1, len(garages))
        self.assertNotIn("floor", garages[0])
        self.assertFalse(garages[0].get("strict_floor", False))
        self.assertEqual(1, constraints["room_counts"]["garage"])
        bathrooms = [room for room in rooms.values() if room["type"] == "bathroom"]
        self.assertEqual(6, len(bathrooms))
        for bathroom in bathrooms:
            owner = rooms[bathroom["ensuite_for_room_id"]]
            self.assertEqual("ensuite_only", bathroom["access"])
            self.assertEqual(bathroom["floor"], owner["floor"])
            self.assertEqual(bathroom["id"], owner["ensuite_id"])

    def test_mixed_private_and_shared_baths_keep_floor_specific_access(self):
        constraints = infer_layout_constraints(
            "Ground floor: 1 bedroom with an attached bathroom, kitchen and living room.\n"
            "First floor: 1 bedroom, 1 shared bathroom and kitchen."
        )
        rooms = {room["id"]: room for room in constraints["requested_rooms"]}
        bathrooms = [room for room in rooms.values() if room["type"] == "bathroom"]
        self.assertEqual(2, len(bathrooms))
        private = next(room for room in bathrooms if room["floor"] == 0)
        shared = next(room for room in bathrooms if room["floor"] == 1)
        owner = rooms[private["ensuite_for_room_id"]]
        self.assertEqual("ensuite_only", private["access"])
        self.assertEqual(0, owner["floor"])
        self.assertEqual(private["id"], owner["ensuite_id"])
        self.assertEqual("shared", shared["access"])
        self.assertNotIn("ensuite_for_room_id", shared)
        self.assertFalse(any(
            set(connection) == {"bedroom", "bathroom"}
            for connection in constraints["connections"]
        ))

    def test_multiline_prompt_overrides_incomplete_generated_room_inventory(self):
        plot = (30.48, 33.46704)
        seed = {
            "style": "modern",
            "site": {"plot": {"width": plot[0], "depth": plot[1]}},
            "house": {"floors": 1},
            "rooms": [
                {"id": "incomplete_bed_1", "type": "bedroom"},
                {"id": "incomplete_bed_2", "type": "bedroom"},
            ],
        }
        solved = self.engine.solve_or_refine_design(seed, SIX_SUITE_PROMPT)
        self.assert_valid_house(plot, design=solved)

    def test_impossible_bathroom_passage_is_still_rejected(self):
        # Three adjacent boxes form living -> utility -> bedroom. There is no
        # public bypass, so connectivity cannot use the utility as a corridor.
        for terminal_type in ("bathroom", "storage_room"):
            with self.subTest(terminal_type=terminal_type):
                rooms = [
                    self.engine._create_room_dict(
                        room_id=room_id, name=room_id, room_type=room_type,
                        x=index * 3.0, y=0.0, z=0.0, w=3.0, d=4.0,
                        materials=self.engine._default_materials(room_type), floor_idx=0,
                    )
                    for index, (room_id, room_type) in enumerate((
                        ("living", "living_room"), ("utility", terminal_type), ("bed", "bedroom"),
                    ))
                ]
                walls = self.engine._compute_floor_walls(rooms, 0.2, 0.0, 0.0, 9.0, 4.0)
                with self.assertRaisesRegex(ValueError, "without using a bathroom or storage room as a passage"):
                    self.engine._generate_doors(rooms, walls, is_ground=True, entrance_side="south")


if __name__ == "__main__":
    unittest.main()
