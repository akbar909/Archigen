"""Offline tests for import, publication, worker hydration and generated designs."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "blender/scripts")]
from utils import asset_catalog as catalog
from import_polyhaven import save, review
from polyhaven_sync import publish, sync_worker
from polyhaven_source import classify, prepare_gltf
from place_furniture import FurnitureCatalog


class Bucket:
    def __init__(self):
        self.data = {}
        self.reads = []

    def head_object(self, Bucket, Key):
        if Key not in self.data:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        data = self.data[Key]
        return {"ContentLength": len(data), "Metadata": {"sha256": sha256(data).hexdigest()}}

    def put_object(self, Bucket, Key, Body, IfNoneMatch, **kwargs):
        assert Key not in self.data and IfNoneMatch == "*"
        self.data[Key] = Body

    def get_object(self, Bucket, Key):
        self.reads.append(Key)
        return {"Body": BytesIO(self.data[Key])}


class ImportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.worker = self.root / "worker"
        self.client = Bucket()
        self.ids = ["ph_sofa", "ph_oak_floor"]
        self.sofa = "assets/furniture/living_room/sofas/ph_sofa.glb"
        self.oak = "assets/textures/floors/ph_oak_floor"
        for ident, path, category in zip(self.ids, [self.sofa, self.oak + ".jpg"], ["sofa", "floor"]):
            files = {path: ident.encode()}
            meta = dict(id=ident, name=ident, category=category, source="Poly Haven", source_url="https://polyhaven.com",
                        room="living_room", style=["modern"], thumbnail_url="")
            if category == "sofa":
                meta.update(kind="model", model_file=path, width=1.8, depth=.8, height=.72)
            else:
                meta.update(kind="texture", texture_file=path)
                files.update({self.oak + suffix + ".jpg": suffix.encode() for suffix in ["_normal", "_roughness"]})
            meta["files"] = {k: sha256(v).hexdigest() for k, v in files.items()}
            save(self.root, meta, files)
        catalog._published_record.cache_clear()
        self.addCleanup(catalog._published_record.cache_clear)

    def push(self, dry=False):
        return publish(self.root, self.ids, self.client, "test", dry)

    def test_incremental_publish_and_worker(self):
        self.assertEqual(self.push(True), 6)
        self.assertFalse(self.client.data)
        self.assertEqual(self.push(), 6)
        self.assertEqual(self.push(), 0)
        self.assertTrue(list(self.client.data)[-1].startswith("assets/metadata/"))
        layout = {"rooms": [{"furniture_requirements": [{"preferred_id": "ph_sofa"}]}]}
        sync_worker(self.client, "test", self.worker, layout)
        sync_worker(self.client, "test", self.worker, layout)
        self.assertEqual(len(self.client.reads), 2)
        self.assertEqual((self.worker / self.sofa).read_bytes(), b"ph_sofa")
        self.assertFalse((self.worker / (self.oak + ".jpg")).exists())
        sync_worker(self.client, "test", self.worker, {"finish": {"s3_key": self.oak + ".jpg"}})
        self.assertEqual(len(self.client.reads), 6)
        models = FurnitureCatalog(str(self.worker))
        self.assertEqual(list(models.catalog), ["ph_sofa"])
        self.assertEqual(models.find_asset("sofa", preferred_id="ph_sofa")["width"], 1.8)

    def test_local_catalog_and_selection(self):
        with patch.object(catalog, "_s3_keys", return_value=[]), patch.object(
            catalog, "METADATA_ROOT", self.root / "metadata"), patch.object(catalog, "ASSET_ROOT", self.root / "assets"):
            entries, _ = catalog.list_uploaded_assets()
            self.assertCountEqual([e["id"] for e in entries], self.ids)
            slot = dict(room_id="r", category="sofa", asset_id="sofa_01_4k",
                        dimensions=dict(width=2, depth=.85, height=.8))
            design = dict(rooms=[dict(id="r", type="living_room")],
                          furniture=[slot, dict(slot, client_edited_3d=True), dict(slot, asset_id="custom"),
                                     dict(slot, dimensions=dict(width=1, depth=.7, height=.8))])
            catalog.select_imported_furniture(design, "classic")
            self.assertEqual(slot["asset_id"], "sofa_01_4k")
            catalog.select_imported_furniture(design, "modern")
            self.assertEqual([s["asset_id"] for s in design["furniture"]],
                             ["ph_sofa", "sofa_01_4k", "custom", "sofa_01_4k"])

    def test_cloud_catalog_requires_complete_upload(self):
        self.push()
        with patch.object(catalog, "get_s3_client", return_value=self.client), patch.object(
                catalog, "_s3_keys", side_effect=lambda: list(self.client.data)):
            self.assertEqual(len(catalog.list_uploaded_assets()[0]), 2)
            del self.client.data[self.oak + "_normal.jpg"]
            self.assertEqual([a["id"] for a in catalog.list_uploaded_assets()[0]], ["ph_sofa"])
            del self.client.data["assets/metadata/ph_sofa.json"]
            self.assertEqual(catalog.list_uploaded_assets()[0], [])

    def test_conflicting_cloud_asset_and_corruption(self):
        self.client.data[self.sofa] = b"foreign"
        with self.assertRaisesRegex(ValueError, "Cloud conflict"):
            self.push()
        self.assertEqual(len(self.client.data), 1)
        (self.root / self.sofa).write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "modified"):
            self.push()

    def test_filter_and_review(self):
        from polyhaven_source import RULES
        for _, category, room, folder in RULES:
            name = "ph_refrigerator" if category == "refrigerator" else "ph_sample"
            self.assertEqual(catalog._classification(f"{folder}/{name}.glb")[1], category)
        for name in ["Broken Sofa", "Weapon", "Table Set", "Toilet Paper"]:
            self.assertFalse(list(classify({"name": name}, False)))
        item = json.loads((self.root / "metadata/ph_sofa.json").read_text())
        item["name"] = "<unsafe>"
        page = self.root / "review.html"
        review([item], page)
        self.assertIn("&lt;unsafe&gt;", page.read_text(encoding="utf-8"))

    def test_interrupted_upload_stays_hidden_and_can_resume(self):
        real = self.client.put_object
        def interrupted(**args):
            if args["Key"].endswith("_normal.jpg"):
                raise IOError("interrupted")
            return real(**args)
        with patch.object(self.client, "put_object", side_effect=interrupted):
            with self.assertRaises(IOError):
                self.push()
        self.assertNotIn("assets/metadata/ph_oak_floor.json", self.client.data)
        self.assertEqual(self.push(), 3)
        self.assertEqual(self.push(), 0)

    def test_traversal_rejected(self):
        with patch("polyhaven_source.download", return_value=b'{"buffers":[{"uri":"../outside.bin"}]}'):
            with self.assertRaisesRegex(ValueError, "Unsafe"):
                prepare_gltf(self.root, {"include": {}, "size": 42})


if __name__ == "__main__":
    unittest.main()
