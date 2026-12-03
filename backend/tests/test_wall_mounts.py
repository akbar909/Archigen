import copy
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'backend'))
sys.path.insert(0, os.path.join(ROOT, 'blender', 'scripts'))
from utils.asset_catalog import _entry, _local_keys
from utils.blender_service import _aligned_wall_item, _canonical_blender_layout
from utils.facade_assets import refresh_facade_assets
from place_furniture import wall_mount_rotation


class WallMountTests(unittest.TestCase):
    def test_generated_facade_assets_mount_outward_and_clear_the_entrance(self):
        for road, axis, cross, outward in [('south', 'x', 'y', -1), ('north', 'x', 'y', 1),
                                            ('west', 'y', 'x', -1), ('east', 'y', 'x', 1)]:
            with self.subTest(road=road):
                face = 2 if outward < 0 else 10
                wall = {'id': 'front_wall', 'type': 'exterior', 'side': road, 'thickness': .24,
                        'start': {axis: 2, cross: face}, 'end': {axis: 10, cross: face}}
                door = {'type': 'main_entrance', 'wall_id': wall['id'], 'width': 1.2, 'height': 2.2,
                        'position': {axis: 5, cross: face, 'z': 0}}
                window = {'wall_id': wall['id'], 'width': 1.2, 'height': 1.2,
                          'position': {axis: 8, cross: face, 'z': 1}}
                floor = {'level': 0, 'elevation': 0, 'floor_height': 3, 'walls': [wall],
                         'doors': [door], 'windows': [window], 'furniture': [], 'rooms': [{'id': 'room'}]}
                design = {'site': {'plot': {'width': 12, 'depth': 12}, 'road': {'side': road}},
                          'project': {'style': 'mediterranean'}, 'floors': [floor]}
                refresh_facade_assets(design)
                assets = design['exterior']['assets']
                self.assertCountEqual(['stylized_gothic_wall_torch_01'] * 2 + ['wall_panel_01'],
                                      [item['asset_id'] for item in assets])
                exported = _canonical_blender_layout(design, 'test', 'mediterranean')
                requirements = exported['rooms'][0]['furniture_requirements']
                self.assertCountEqual([item['id'] for item in assets], exported['expected_inventory']['furniture_ids'])
                for item, requirement in zip(assets, requirements):
                    self.assertEqual('wall_exact', requirement['placement_hint'])
                    self.assertEqual('exterior_ground', requirement['room_id'])
                    self.assertAlmostEqual(face + outward * .12, requirement['wall_anchor'][cross])
                    normal = requirement['wall_normal']
                    self.assertEqual(outward, normal['x'] if cross == 'x' else -normal['z'])
                    self.assertGreater((item['position'][cross] - item['wall_anchor'][cross]) * outward, 0)
                    for opening in (door, window):
                        self.assertGreaterEqual(abs(item['position'][axis] - opening['position'][axis]),
                                                (item['dimensions']['width'] + opening['width']) / 2)

                snapshot = copy.deepcopy(assets)
                refresh_facade_assets(design)
                self.assertEqual(snapshot, design['exterior']['assets'])
                floor['windows'] = [{**window, 'width': 8, 'position': {axis: 6, cross: face, 'z': .3}}]
                refresh_facade_assets(design)
                self.assertEqual([], design['exterior']['assets'])
                design['exterior']['assets'] = [{**snapshot[0], 'client_edited_3d': True}]
                design['deleted_furniture_ids'] = [snapshot[1]['id']]
                floor['windows'] = []
                refresh_facade_assets(design)
                self.assertEqual({**snapshot[0], 'client_edited_3d': True}, design['exterior']['assets'][0])
                self.assertNotIn(snapshot[1]['id'], [item['id'] for item in design['exterior']['assets']])

    def test_exterior_facade_panels_keep_outside_face_when_rebuilt(self):
        room = {'id': 'room', 'position': {'x': 0, 'y': 0, 'z': 3}, 'dimensions': {'width': 5, 'depth': 4}}
        for side, normal, anchor in [('back', {'x': 0, 'z': 1}, {'x': 2, 'y': -.1}),
                                     ('front', {'x': 0, 'z': -1}, {'x': 2, 'y': 4.1}),
                                     ('left', {'x': -1, 'z': 0}, {'x': -.1, 'y': 2}),
                                     ('right', {'x': 1, 'z': 0}, {'x': 5.1, 'y': 2})]:
            item = {'id': 'panel', 'room_id': 'room', 'wall_mounted': True, 'wall_side': side, 'wall_face': 'exterior',
                    'wall_normal': normal, 'wall_anchor': anchor, 'position': {'x': 2, 'y': 2, 'z': 3},
                    's3_key': 'assets/architecture/walls/designs/wall_panel_01.glb',
                    'dimensions': {'width': .8, 'depth': .1, 'height': 1}, 'wall_orientation_version': 1}
            exported = _canonical_blender_layout({'floors': [{'rooms': [room], 'furniture': [item]}]}, 'test', 'modern')
            requirement = exported['rooms'][0]['furniture_requirements'][0]
            self.assertEqual(normal, requirement['wall_normal'])
            self.assertEqual('exterior', requirement['wall_face'])
            x, y, _ = requirement['position']
            self.assertGreater((x-anchor['x'])*normal['x']-(y-anchor['y'])*normal['z'], .05)
            legacy = {**item, 'wall_normal': {key: -value for key, value in normal.items()}}
            del legacy['wall_face']
            self.assertEqual(normal, _aligned_wall_item(legacy, room)['wall_normal'])

    def test_reviewed_front_axes_replace_bounding_box_guesses(self):
        for key, yaw in [('lighting/wall_sconces/wall_lamp_02.glb', 0),
                         ('lighting/wall_sconces/stylized_gothic_wall_torch_01.glb', 0),
                         ('decorations/wall_art/cafe_wall_pictures_03.glb', -90)]:
            entry = _entry('assets/' + key, 'test')
            self.assertEqual(yaw, entry['canonical_yaw_offset_deg'])
            self.assertTrue(entry['mounting']['orientation_verified'])

    def test_every_wall_catalog_entry_has_reviewed_axes(self):
        entries = [_entry(key, 'test') for key in _local_keys()]
        wall = [entry for entry in entries if entry and entry['group'] in ('wall_decor', 'wall_panel', 'curtain')]
        self.assertEqual(18, len(wall))
        self.assertIsNone(_entry('assets/decorations/wall_art/wall_art_01.glb', 'test'))
        self.assertTrue(all(entry['mounting']['orientation_verified'] for entry in wall))

    def test_standing_mirror_and_desk_clock_are_not_wall_options(self):
        for key, category in [('decorations/mirrors/mirror_a_01.glb', 'floor_mirror'),
                              ('decorations/clocks/clock_01.glb', 'table_clock')]:
            entry = _entry('assets/' + key, 'test')
            self.assertEqual(('furniture', category), (entry['group'], entry['category']))

    def test_blender_and_browser_rotations_have_opposite_sign_on_side_walls(self):
        for side, degrees in [('front', 0), ('back', 180), ('left', 90), ('right', -90)]:
            self.assertEqual(degrees, wall_mount_rotation({'wall_side': side}))
        self.assertEqual(-90, wall_mount_rotation({'wall_normal': {'x': -1, 'z': 0}}))

    def test_legacy_dimensions_and_orientation_are_reconciled_without_mutating_snapshot(self):
        item = {'id': 'lamp', 'asset_id': 'wall_lamp_02', 'wall_mounted': True, 'wall_side': 'right',
                'canonical_yaw_offset_deg': 90, 's3_key': 'assets/lighting/wall_sconces/wall_lamp_02.glb',
                'dimensions': {'width': 1, 'depth': 0.3, 'height': 1.2}, 'position': {'x': 4.7, 'y': 2, 'z': 0}, 'room_id': 'room'}
        room = {'id': 'room', 'position': {'x': 0, 'y': 0}, 'dimensions': {'width': 5, 'depth': 4}}
        before = copy.deepcopy(item)
        aligned = _aligned_wall_item(item, room)
        self.assertEqual(0, aligned['canonical_yaw_offset_deg'])
        self.assertAlmostEqual(1.2, aligned['dimensions']['height'])
        self.assertEqual(before, item)
        exported = _canonical_blender_layout({'floors': [{'rooms': [room], 'furniture': [item]}]}, 'test', 'modern')
        requirement = exported['rooms'][0]['furniture_requirements'][0]
        self.assertEqual('right', requirement['wall_side'])
        self.assertEqual(0, requirement['canonical_yaw_offset_deg'])


if __name__ == '__main__':
    unittest.main()
