import itertools
import unittest
from copy import deepcopy

from utils.frontage import COMPASS, SIDES, parse_frontage, requested_frontage, resolve_frontage
from utils.architectural_preflight import validate_and_repair_design
from utils.architectural_refinement import apply_targeted_refinement
from utils.architectural_schema_v3 import validate_schema_v3
from utils.layout_engine import ArchitecturalLayoutEngine


def house(road="south", frontage=None):
    return ArchitecturalLayoutEngine(unit="meters").generate_layout({
        "plot": {"width": 12, "depth": 16}, "orientation": road, "strict_room_program": True,
        "rooms": [{"id": "living", "type": "living_room"}], "frontage": frontage,
    })


class FrontageTests(unittest.TestCase):
    def test_four_orientations_with_partial_returns_and_full_perimeters(self):
        for road in COMPASS:
            doc = house(road)
            ext = doc["exterior"]
            self.assertFalse(ext["gate"]["enabled"])
            self.assertFalse(ext["boundary_wall"]["enabled"])
            for sides, gate, join in [
                ([], "site", "plot"), (["front"], "site", "plot"), (list(SIDES), "site", "plot"),
                (["left","right"], "site", "plot"), (["left","right","front"], "site", "house"),
                (["back","left"], "integrated", "plot"), (list(SIDES), "none", "plot"),
            ]:
                with self.subTest(road=road, sides=sides, gate=gate, join=join):
                    ext["frontage"] = dict(sides=sides, gate=gate, connection=join)
                    resolve_frontage(doc)
                    checked, report = validate_and_repair_design(doc)
                    self.assertEqual([], report["critical_errors"])
                    self.assertEqual(ext, checked["exterior"])
                    valid, errors = validate_schema_v3(checked)
                    self.assertTrue(valid, errors)
                    walls = ext["boundary_wall"]["segments"]
                    posts = ext["gate"]["posts"]
                    self.assertEqual(2 if gate == "site" else 0, len(posts))
                    self.assertEqual(gate == "integrated", bool(ext["gate"]["host_door_id"]))
                    self.assertEqual(len(sides)+int("front" in sides)+(2 if join == "house" else 0), len(walls))
                    def rect(b):
                        return b["x"], b["y"], b["x"]+b["width"], b["y"]+b["depth"]
                    boxes = [rect(b) for b in walls+posts]
                    for x,y,u,v in boxes:
                        self.assertTrue(-.001 <= x < u <= 12.001 and -.001 <= y < v <= 16.001)
                    for (x,y,u,v), (a,b,c,d) in itertools.combinations(boxes, 2):
                        self.assertTrue(min(u,c)-max(x,a)<.001 or min(v,d)-max(y,b)<.001)
                    p = ext["entrance_path"]["start"]
                    axis = "y" if road in ("west","east") else "x"
                    for wall in walls:
                        if wall["side"] == road:
                            self.assertFalse(wall[axis] < p[axis] < wall[axis]+wall["width" if axis == "x" else "depth"])

    def test_prompt_and_local_edits_preserve_rooms(self):
        doc = house(frontage={"sides":list(SIDES), "gate":"site"})
        rooms = deepcopy(doc["rooms"])
        for prompt,sides,gate in [("remove the boundary wall", [], "site"),
                                  ("left and right boundary walls with main gate", ["right","left"], "site"),
                                  ("no gate", ["right","left"], "none"),
                                  ("open frontage", [], "none"),
                                  ("gate integrated into the house", [], "integrated")]:
            doc, report = apply_targeted_refinement(doc, prompt)
            self.assertEqual([], report["errors"])
            self.assertEqual(rooms, doc["rooms"])
            self.assertEqual(sides, doc["exterior"]["frontage"]["sides"])
            self.assertEqual(gate, doc["exterior"]["frontage"]["gate"])

    def test_wizard_negative_overrides_and_gate_only(self):
        constraints = dict(source="home_wizard", features={"entrance_gate":True})
        self.assertEqual([], requested_frontage("", constraints)["sides"])
        constraints.update(feature_configs={"frontage":{"sides":list(SIDES),"gate":"site"}},
                           special_requirements="No boundry wall, keep the gate")
        self.assertEqual([], requested_frontage("", constraints)["sides"])
        self.assertEqual("none", parse_frontage("without a main gate")["gate"])
        self.assertIsNone(parse_frontage("move the kitchen window"))
        self.assertEqual([], parse_frontage("Do not build a boundary wall, just a main gate")["sides"])
        self.assertEqual([], parse_frontage("No gate or boundary wall")["sides"])
        self.assertEqual("none", parse_frontage("Never add a vehicle gate")["gate"])

    def test_wizard_text_and_partial_sides(self):
        parsed = parse_frontage("Frontage: front + left + right boundary walls, gate at road, 1.8 m concrete, return to house.")
        self.assertEqual(["front","right","left"], parsed["sides"])
        self.assertEqual("house", parsed["connection"])
        self.assertEqual("site", parsed["gate"])
        self.assertEqual("none", parse_frontage("Frontage: no boundary walls, no gate.")["gate"])
        self.assertEqual(["right","left"], parse_frontage("No front wall, left and right walls with gate")["sides"])

    def test_site_wall_is_clipped_at_house_and_posts_cannot_cross_it(self):
        doc = house(frontage={"sides":["front"]})
        room = doc["floors"][0]["rooms"][0]
        room["position"]["y"] = .1
        resolve_frontage(doc)
        for box in doc["exterior"]["boundary_wall"]["segments"]:
            self.assertTrue(box["x"]+box["width"] <= room["position"]["x"] or
                            box["x"] >= room["position"]["x"]+room["dimensions"]["width"])
        doc["exterior"]["frontage"]["gate"] = "site"
        with self.assertRaisesRegex(ValueError, "overlap"):
            resolve_frontage(doc)
