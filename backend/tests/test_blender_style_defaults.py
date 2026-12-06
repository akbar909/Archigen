import os
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BLENDER_SCRIPTS = os.path.join(PROJECT_ROOT, "blender", "scripts")
if BLENDER_SCRIPTS not in sys.path:
    sys.path.insert(0, BLENDER_SCRIPTS)

from generate_house import (  # noqa: E402
    _select_door_model_path,
    _select_house_wall_config,
    _wall_specific_override,
)
from generate_house_structure import _wall_segments_at_junctions  # noqa: E402


class BlenderStyleDefaultsTests(unittest.TestCase):
    def test_wall_joints_fill_the_outside_corner_and_butt_internal_partitions(self):
        walls = [
            {"type":"exterior", "side":"south", "start":{"x":0, "y":0}, "end":{"x":4, "y":0}},
            {"type":"exterior", "side":"east", "start":{"x":4, "y":0}, "end":{"x":4, "y":3}},
            {"type":"interior", "start":{"x":2, "y":0}, "end":{"x":2, "y":3}},
        ]
        joined = _wall_segments_at_junctions(walls, .2)
        self.assertEqual((0, 4.1, {(0, 1)}, set()), joined[0])
        self.assertEqual((.1, 3, set(), {-1}), joined[1])
        self.assertEqual((.1, 3, set(), {-1}), joined[2])

    def test_only_aligned_wall_ends_share_a_closed_seam(self):
        walls = [
            {"start": {"x": 0, "y": 0}, "end": {"x": 4, "y": 0}},
            {"start": {"x": 8, "y": 0}, "end": {"x": 4.01, "y": 0}},
            {"start": {"x": 8.1, "y": 0}, "end": {"x": 10, "y": 0}},
            {"start": {"x": 0, "y": 0, "z": 3}, "end": {"x": 4, "y": 0, "z": 3}},
            {"start": {"x": 4, "y": .01}, "end": {"x": 8, "y": .01}},
        ]
        joined = _wall_segments_at_junctions(walls, .2)
        self.assertAlmostEqual(4.005, joined[0][1])
        self.assertEqual(joined[0][1], joined[1][0])
        self.assertEqual({1}, joined[0][3])
        self.assertEqual((8.1, 10, set(), set()), joined[2])
        self.assertTrue(all(not joined[i][3] for i in (1, 2, 3, 4)))

    def test_perpendicular_wall_ends_join_the_face_of_the_through_wall(self):
        walls = [
            {"start": {"x": 4, "y": 0}, "end": {"x": 4, "y": 6}, "thickness": .2},
            {"start": {"x": 0, "y": 2}, "end": {"x": 4, "y": 2}, "thickness": .15},
            {"start": {"x": 8, "y": 4}, "end": {"x": 4.108, "y": 4}, "thickness": .15},
            {"start": {"x": 0, "y": 5}, "end": {"x": 3.86, "y": 5}, "thickness": .15},
        ]
        joined = _wall_segments_at_junctions(walls, .2)
        self.assertEqual((0, 6, set(), set()), joined[0])
        self.assertEqual((0, 3.9, set(), {1}), joined[1])
        self.assertEqual((4.1, 8, set(), {-1}), joined[2])
        self.assertEqual((0, 3.86, set(), set()), joined[3])

    def test_wall_can_join_perpendicular_walls_at_both_ends(self):
        walls = [
            {"start": {"x": 0, "y": 0}, "end": {"x": 5, "y": 0}},
            {"start": {"x": 0, "y": 4}, "end": {"x": 5, "y": 4}},
            {"start": {"x": 2, "y": 0}, "end": {"x": 2, "y": 4}, "thickness": .15},
        ]
        joined = _wall_segments_at_junctions(walls, .2)
        self.assertEqual((.1, 3.9, set(), {-1, 1}), joined[2])

    def test_split_through_wall_covers_the_full_width_of_a_t_joint(self):
        walls = [
            {"start": {"x": 0, "y": 0}, "end": {"x": 2, "y": 0}},
            {"start": {"x": 2, "y": 0}, "end": {"x": 5, "y": 0}},
            {"start": {"x": 2, "y": 0}, "end": {"x": 2, "y": 3}, "thickness": .15},
        ]
        joined = _wall_segments_at_junctions(walls, .2)
        self.assertEqual((.1, 3, set(), {-1}), joined[2])

    def test_one_dominant_wall_style_is_used_for_the_house(self):
        rooms = [
            {"walls": {"pattern": "brick", "color": [0.4, 0.2, 0.1]}},
            {"walls": {"pattern": "plain", "color": [1.0, 1.0, 1.0]}},
            {"walls": {"pattern": "brick", "color": [0.5, 0.3, 0.2]}},
        ]
        self.assertEqual(
            {"pattern": "brick", "color": [0.4, 0.2, 0.1]},
            _select_house_wall_config(rooms),
        )

    def test_building_wall_style_and_per_wall_override_are_explicit(self):
        configured = {"pattern": "painted", "color": "#123456"}
        selected = _select_house_wall_config([], configured)
        self.assertEqual("painted", selected["pattern"])
        self.assertEqual("brick", _select_house_wall_config([], "brick")["pattern"])
        self.assertEqual({}, _wall_specific_override({"connected_rooms": ["living_01"]}))
        self.assertEqual(
            "wood_panel",
            _wall_specific_override({"material_override": {"pattern": "wood_panel"}})["pattern"],
        )

    def test_one_default_door_is_used_unless_opening_requests_another(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("door_standard.glb", "door_standard_02.glb", "door_standard_03.glb"):
                Path(directory, name).touch()

            self.assertEqual(
                "door_standard.glb",
                os.path.basename(_select_door_model_path(directory)),
            )
            self.assertEqual(
                "door_standard_03.glb",
                os.path.basename(_select_door_model_path(directory, "door_standard_03")),
            )
            self.assertEqual(
                "door_standard.glb",
                os.path.basename(_select_door_model_path(directory, "missing_door")),
            )


if __name__ == "__main__":
    unittest.main()
