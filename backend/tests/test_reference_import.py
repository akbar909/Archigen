import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from reference_import import build
from utils.design_quality import lounge_spacing, reference_distance


class ReferenceImportTests(unittest.TestCase):
    def test_real_category_names_and_ambiguous_ids(self):
        from reference_import import front_distances
        models = {"s": "Three-Seat / Multi-seat Sofa", "t": "Coffee Table",
                  "x": "Footstool / Sofastool / Bed End Stool / Stool"}
        scene = {"furniture": [dict(uid=i, jid=j) for i, j in
                               [("1","s"),("1","s"),("2","x"),("3","t"),("4","s"),("4","x")]],
                 "scene": {"room": [{"children": [
                     dict(ref="1", pos=[1.4, 2, 0]), dict(ref="2", pos=[1, 0, 0]),
                     dict(ref="3", pos=[0, 0, 0]), dict(ref="4", pos=[.9, 0, 0]),
                     dict(ref="3", pos=[float("nan"), 0, 0]),
                     dict(ref="3", pos=[0, 1e30, 0])]}]}}
        self.assertEqual([1.4], list(front_distances(scene, models)))

    def test_metadata_validation_and_coverage(self):
        from front_statistics import analyze, validate_models
        row = {"model_id":"00000000-0000-0000-0000-000000000001", "category":None,
               "super-category":"Others", "style":"Modern", "theme":None, "material":None}
        with self.assertRaises(ValueError):
            validate_models([row, row])
        with self.assertRaises(ValueError):
            validate_models([dict(row, model_id="bad")])
        with tempfile.TemporaryDirectory() as folder, patch("front_statistics.CACHE", Path(folder)):
            file = Path(folder)/"scene.json"
            data = {"sha256":"fixture", "unresolved":0,
                    "furniture":[dict(uid=k, jid=k, valid=True, sourceCategoryId=None, title="Door")
                                 for k in (row["model_id"], "missing")],
                    "scene":{"room":[{"type":"Kitchen","children":[
                        dict(ref=k,pos=[0,0,0]) for k in (row["model_id"],"missing","missing")]}]}}
            file.write_text(json.dumps(data))
            results = analyze([file], [row])
            self.assertEqual(2, results["summary"]["placements"]["absent"])
            self.assertEqual(1, results["summary"]["placements"]["no_category"])
            self.assertEqual({"door":2}, results["missing_titles"])

    def test_reviewed_pairs_only(self):
        from utils.layout_engine import ArchitecturalLayoutEngine
        doc = ArchitecturalLayoutEngine(unit="meters").generate_layout({
            "rooms":[dict(type="living_room")], "plot":dict(width=10,depth=12)})
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"doc.json").write_text(json.dumps(doc))
            record = dict(source="archigen", id="one", family="one", split="test",
                          path="doc.json", license="fixture", prompt="Living room", reviewer="test")
            manifest = root/"manifest.json"
            pairs = []
            manifest.write_text(json.dumps([record]))
            build(manifest, pairs)
            self.assertFalse(pairs)
            manifest.write_text(json.dumps([dict(record, review="approved")]))
            build(manifest, pairs)
            self.assertEqual("Living room", pairs[0]["prompt"])
            self.assertEqual("test", pairs[0]["provenance"]["split"])

    def test_fixture_import_prevents_split_leakage_and_bounds_spacing(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def save(name, data):
                (root / name).write_text(json.dumps(data), encoding="utf-8")
            save("models.json", [{"model_id":"s", "category":"Sofa"}, {"model_id":"t","category":"Coffee Table"}])
            save("scene.json", {"furniture":[dict(uid="1",jid="s"),dict(uid="2",jid="t")],
                 "scene":{"room":[{"children":[dict(ref="1", pos=[0,0,0]), dict(ref="2",pos=[0,1,2])]}]}})
            (root / "floor.svg").write_text('<svg><g class="Space Bedroom"/><g class="Window"/></svg>')
            save("annotation.json", dict(planes=[{}], lines=[{}], junctions=[{}], semantics=[],
                                        planeLineMatrix=[[1]], lineJunctionMatrix=[[1]]))
            manifest = root / "manifest.json"
            items = [dict(source=kind, path=file, id=kind, family=kind, split="train",
                          license="synthetic fixture", models="models.json")
                     for kind,file in (("3d-front","scene.json"),("cubicasa","floor.svg"),("structured3d","annotation.json"))]
            save("manifest.json", items)
            result = build(manifest)
            self.assertEqual(2, result["sofa_table_distance"])
            with patch("utils.design_quality.reference_index", return_value=result):
                self.assertEqual(1.55, lounge_spacing())
            self.assertEqual(1, result["sources"][1]["annotations"]["Window"])
            self.assertEqual(1, result["sources"][2]["annotations"]["planes"])
            save("manifest.json", items+[dict(items[0], id="copy", family="other", split="test")])
            with self.assertRaisesRegex(ValueError, "cross splits"):
                build(manifest)

    def test_rplan_instances_preserve_adjacency_and_holdout_exclusion(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Offline RPLAN import uses Pillow")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            mask = Image.new("RGBA", (20,10))
            mask.paste((0,0,1,255), (0,0,8,10))
            mask.paste((0,2,2,255), (10,0,20,10))
            mask.save(root / "plan.png")
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps([dict(source="rplan", id="a", family="a", split="test",
                license="fixture", path="plan.png", labels={"0":"living_room","2":"kitchen"})]))
            rows = build(manifest)["plans"]
            self.assertEqual(["kitchen/living_room"], rows[0]["links"])
            self.assertEqual([1.25], rows[0]["ratios"]["living_room"])
            self.assertIsNone(reference_distance(rows[0], rows))
            self.assertEqual((0, "a/0"), reference_distance(rows[0], [dict(rows[0], split="train")]))
