"""Guest sessions reuse the workspace without sharing a project owner."""

import copy
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit
from unittest.mock import Mock, patch

import jwt
from bson import ObjectId
from flask import Flask, jsonify
from pymongo.errors import DuplicateKeyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from routes.auth import auth_bp
from routes.chat import chat_bp
from routes.guest_samples import guest_samples_bp, _ROOT
from utils.guest_sessions import GuestError, _ensure_rate_expiration
from utils.guest_storage import cleanup_expired_guests, guest_model_url


def _get(doc, key):
    for part in key.split("."):
        doc = (doc or {}).get(part)
    return doc


def _matches(doc, query):
    for key, expected in query.items():
        if key == "$or":
            if not any(_matches(doc, branch) for branch in expected):
                return False
            continue
        found = _get(doc, key)
        if isinstance(expected, dict):
            if found is None:
                return False
            for operator, value in expected.items():
                if operator == "$gt" and found <= value or operator == "$lt" and found >= value:
                    return False
                if operator == "$lte" and found > value:
                    return False
        elif found != expected:
            return False
    return True


class Rows(list):
    def sort(self, field, direction):
        return Rows(sorted(self, key=lambda row: row[field], reverse=direction < 0))

    def limit(self, count):
        return self[:count]


class Collection:
    """Model just the Mongo operations exercised by these route tests."""

    def __init__(self):
        self.rows = Rows()

    def create_index(self, *args, **kwargs):
        pass

    def insert_one(self, row):
        row.setdefault("_id", ObjectId())
        if any(old["_id"] == row["_id"] for old in self.rows):
            raise DuplicateKeyError("duplicate id")
        self.rows.append(copy.deepcopy(row))
        return SimpleNamespace(inserted_id=row["_id"])

    def find(self, query, *args, **kwargs):
        return Rows(copy.deepcopy(row) for row in self.rows if _matches(row, query))

    def find_one(self, query, *args, sort=(), **kwargs):
        results = self.find(query)
        for field, direction in reversed(sort):
            results = results.sort(field, direction)
        return results[0] if results else None

    def update_one(self, query, update, upsert=False):
        doc = next((row for row in self.rows if _matches(row, query)), None)
        matched = doc is not None
        if doc is None:
            if not upsert:
                return SimpleNamespace(matched_count=0)
            doc = {key: value for key, value in query.items() if not key.startswith("$") and not isinstance(value, dict)}
            doc.update(update.get("$setOnInsert", {}))
            self.insert_one(doc)
            doc = self.rows[-1]
        for operation in ("$set", "$inc", "$max", "$unset"):
            for key, value in update.get(operation, {}).items():
                fields = key.split(".")
                target = doc
                for part in fields[:-1]:
                    target = target.setdefault(part, {})
                field = fields[-1]
                if operation == "$unset":
                    target.pop(field, None)
                elif operation == "$inc":
                    target[field] = target.get(field, 0) + value
                elif operation == "$max":
                    target[field] = max(target.get(field, 0), value)
                else:
                    target[field] = copy.deepcopy(value)
        return SimpleNamespace(matched_count=int(matched))

    def find_one_and_update(self, query, update, **kwargs):
        self.update_one(query, update)
        return self.find_one(query)

    def delete_many(self, query):
        self.rows[:] = [row for row in self.rows if not _matches(row, query)]

    def delete_one(self, query):
        self.rows.remove(next(row for row in self.rows if _matches(row, query)))


class GuestWorkspaceTests(unittest.TestCase):
    def setUp(self):
        db = {name: Collection() for name in ("guest_sessions", "guest_session_rate", "guest_build_slots",
                                               "users", "projects", "designs", "versions")}
        self.db = db
        _ensure_rate_expiration.cache_clear()
        self.addCleanup(_ensure_rate_expiration.cache_clear)
        for module in ("utils.db", "utils.guest_sessions"):
            patcher = patch(f"{module}.get_db", return_value=db)
            patcher.start()
            self.addCleanup(patcher.stop)
        env = patch.dict("os.environ", {"GUEST_JWT_SECRET": "test-secret-for-guest-signing-123456",
                                         "GUEST_S3_BUCKET": "test-archigen-private",
                                         "GUEST_PROJECTS": "2", "GUEST_BUILDS": "2",
                                         "GUEST_SESSIONS_PER_IP_HOUR": "8"})
        env.start()
        self.addCleanup(env.stop)
        app = Flask(__name__)
        app.register_blueprint(auth_bp, url_prefix="/api")
        app.register_blueprint(chat_bp, url_prefix="/api")
        app.register_blueprint(guest_samples_bp, url_prefix="/api")
        app.register_error_handler(GuestError, lambda exc: (jsonify(error=str(exc)), exc.status))
        self.client = app.test_client()

    def start(self):
        response = self.client.post("/api/auth/guest", json={"guest_id": str(ObjectId())})
        self.assertEqual(response.status_code, 201)
        payload = response.json
        self.assertNotIn("email", payload["user"])
        return ObjectId(payload["user"]["id"]), {"Authorization": "Bearer " + payload["token"]}

    def test_two_guests_generate_and_edit_only_owned_projects(self):
        _, a = self.start()
        _, b = self.start()
        project = self.client.post("/api/projects", headers=a, json={"name": "My house"}).json["project"]
        url = f"/api/projects/{project['id']}"
        self.assertEqual(self.client.get(url, headers=b).status_code, 404)
        self.assertEqual(self.client.get("/api/projects", headers=b).json["projects"], [])
        self.assertEqual(self.client.post(url + "/generate", headers=b, json={}).status_code, 404)
        original = json.loads((_ROOT / "test_1_single_storey" / "design.json").read_text(encoding="utf-8"))
        with patch("routes.chat.generate_home_design", return_value=original) as provider:
            res = self.client.post(url + "/generate", headers=a, json={
                "prompt": "Design a single-storey house with a living room, kitchen and two bedrooms.",
            })
        self.assertEqual(200, res.status_code, res.json)
        provider.assert_called_once()
        version = res.json["version"]
        self.assertEqual(404, self.client.get(f"/api/versions/{version['id']}", headers=b).status_code)
        self.assertEqual(404, self.client.post(f"{url}/versions/{version['id']}/generate-3d", headers=b).status_code)
        res = self.client.post(url + "/versions", headers=a, json={"base_version_id": version["id"], "note": "First edit"})
        self.assertEqual(201, res.status_code, res.json)
        self.assertEqual(200, self.client.get(f"/api/versions/{version['id']}", headers=a).status_code)
        self.assertEqual(201, self.client.post("/api/projects", headers=a, json={"name": "Second"}).status_code)
        self.assertEqual(429, self.client.post("/api/projects", headers=a, json={"name": "Third"}).status_code)

    def test_samples_preview_read_only_before_creating_separate_workspace_copies(self):
        _, a = self.start()
        _, b = self.start()
        for slug, floors in (("single-storey", 1), ("double-storey", 2)):
            route = f"/api/guest/samples/{slug}"
            before = len(self.db["projects"].rows)
            res = self.client.get(route, headers=a)
            self.assertEqual(floors, len(res.json["design"]["floors"]))
            self.assertEqual(before, len(self.db["projects"].rows))
            dining = [item for item in res.json["design"]["furniture"] if item["category"] in {"dining_table", "dining_chair"}]
            self.assertEqual(1, len(dining))
            self.assertIn("with_chairs", dining[0]["asset_id"])
            self.assertTrue(any(item["category"] == "plant" for item in res.json["design"]["exterior"]["assets"]))
            sinks = [item for item in res.json["design"]["furniture"] if item["category"] == "sink"]
            self.assertEqual({"bathroom_sink", "kitchen_sink"}, {item["asset"] for item in sinks})
            self.assertEqual({"sink_001_kitchen"}, {item["asset_id"] for item in sinks})
            model_path = urlsplit(res.json["design"]["glb_url"]).path
            self.assertEqual(route + "/showcase-v3.glb", model_path)
            model = self.client.get(model_path, headers={"Range": "bytes=0-11"})
            self.assertEqual(206, model.status_code)
            self.assertEqual(b"glTF", model.data[:4])
            model.close()
            copy_a = self.client.post(route + "/open", headers=a).json
            copy_b = self.client.post(route + "/open", headers=b).json
            self.assertNotEqual(copy_a["project_id"], copy_b["project_id"])
            self.assertEqual(copy_a, self.client.post(route + "/open", headers=a).json)
            saved = self.client.get(f"/api/versions/{copy_a['version_id']}", headers=a).json["version"]
            self.assertEqual(res.json["design"]["glb_url"], saved["glb_url"])
            self.assertEqual(404, self.client.get(f"/api/versions/{copy_a['version_id']}", headers=b).status_code)

    def test_retired_showcase_copy_keeps_its_plan_and_updates_legacy_sinks(self):
        owner, guest = self.start()
        version_id = self.db["versions"].insert_one({
            "user_id": owner, "project_id": ObjectId(), "glb_url": "sample-model-v2:single-storey",
            "design": {"layout_approved": True, "furniture": [
                {"id": "vanity", "asset_id": "sink_001", "position": {"x": 1, "y": 2, "z": 0}},
                {"id": "toilet", "asset_id": "toilet_001"},
            ]},
        }).inserted_id
        version = self.client.get(f"/api/versions/{version_id}", headers=guest).json["version"]
        self.assertFalse(version["has_glb"])
        self.assertTrue(version["design"]["layout_approved"])
        sink, toilet = version["design"]["furniture"]
        self.assertEqual("sink_001_kitchen", sink["asset_id"])
        self.assertEqual({"x": 1, "y": 2, "z": 0}, sink["position"])
        self.assertEqual("toilet_001", toilet["asset_id"])

    def test_asset_catalog_uses_the_freestanding_sink_during_inventory_refresh(self):
        _, guest = self.start()
        standing = "assets/furniture/kitchen/sink_001.glb"
        stale = "assets/furniture/bathroom/vanities/sink_001.glb"
        with patch("utils.asset_catalog._s3_keys", return_value=[standing, stale]):
            assets = self.client.get("/api/assets/catalog", headers=guest).json["assets"]
        self.assertEqual([(standing, "sink_001_kitchen", "sink")], [
            (asset["s3_key"], asset["id"], asset["category"]) for asset in assets
        ])

    def test_signup_preserves_owner_and_revokes_guest_token(self):
        owner, guest = self.start()
        project = self.client.post("/api/projects", headers=guest, json={"name": "Keep me"}).json["project"]
        res = self.client.post("/api/auth/register", headers=guest, json={
            "email": "tester@example.org", "password": "guest-test-password", "name": "Test",
            "keep_guest_projects": True,
        })
        self.assertEqual(201, res.status_code, res.json)
        self.assertEqual(str(owner), res.json["user"]["id"])
        url = f"/api/projects/{project['id']}"
        self.assertEqual(401, self.client.get(url, headers=guest).status_code)
        member = {"Authorization": "Bearer " + res.json["token"]}
        self.assertEqual(200, self.client.get(url, headers=member).status_code)

    def test_guest_build_uses_shared_worker_route_and_releases_its_slot(self):
        owner, guest = self.start()
        _, other = self.start()
        sample = "/api/guest/samples/{}/open"
        first = self.client.post(sample.format("single-storey"), headers=guest).json
        second = self.client.post(sample.format("double-storey"), headers=guest).json
        key = f"guest-projects/{owner}/house.glb"
        jobs = []

        def build_url(sample_copy):
            return f"/api/projects/{sample_copy['project_id']}/versions/{sample_copy['version_id']}/generate-3d"

        with patch("routes.chat.threading.Thread", side_effect=lambda target, **_: Mock(start=lambda: jobs.append(target))), \
                patch("routes.chat.generate_3d_house_model", return_value=key) as worker, \
                patch("utils.guest_storage.generate_presigned_url", return_value="https://private.example/model.glb?signed"):
            first_build = self.client.post(build_url(first), headers=guest, json={"force": True})
            self.assertEqual(202, first_build.status_code, first_build.json)
            self.assertEqual(429, self.client.post(build_url(second), headers=guest, json={"force": True}).status_code)
            self.assertEqual(404, self.client.post(build_url(first), headers=other, json={"force": True}).status_code)
            self.assertEqual(1, len(jobs))
            jobs[0]()
            self.assertEqual(str(owner), worker.call_args.kwargs["guest_owner"])
            saved = self.client.get(f"/api/versions/{first['version_id']}", headers=guest)
            self.assertEqual("https://private.example/model.glb?signed", saved.json["version"]["glb_url"])
            self.assertNotIn(key, saved.get_data(as_text=True))
            next_build = self.client.post(build_url(second), headers=guest, json={"force": True})
            self.assertEqual(202, next_build.status_code, next_build.json)

    def test_forged_and_expired_guest_tokens_are_rejected(self):
        owner, guest = self.start()
        token = guest["Authorization"].split()[1]
        claims = jwt.decode(token, options={"verify_signature": False})
        forged = jwt.encode({**claims, "sub": str(ObjectId())}, "unauthorized-guest-signing-key-123", algorithm="HS256")
        self.assertEqual(401, self.client.get("/api/projects", headers={"Authorization": "Bearer " + forged}).status_code)
        self.db["guest_sessions"].update_one({"_id": owner}, {"$set": {"expires_at": dt.datetime.utcnow()}})
        self.assertEqual(401, self.client.get("/api/projects", headers=guest).status_code)

    def test_private_model_signing_and_expiry_cleanup_are_owner_bound(self):
        owner, guest = self.start()
        other, _ = self.start()
        self.client.post("/api/projects", headers=guest, json={"name": "Disposable"})
        self.db["guest_sessions"].update_one({"_id": owner}, {"$set": {
            "expires_at": dt.datetime.utcnow() - dt.timedelta(hours=1), "usage.builds": 1,
        }})
        self.db["users"].insert_one({"_id": other})
        self.db["guest_sessions"].update_one({"_id": other}, {"$set": {
            "expires_at": dt.datetime.utcnow() - dt.timedelta(hours=1),
        }})
        key = f"guest-projects/{owner}/house.glb"
        with patch("utils.guest_storage.generate_presigned_url", return_value="signed") as sign:
            self.assertIsNone(guest_model_url(key, other))
            self.assertEqual("signed", guest_model_url(key, owner))
            sign.assert_called_once_with(key, expires_in=900, bucket="test-archigen-private")
        client = Mock()
        pager = client.get_paginator.return_value
        pager.paginate.return_value = [{"Contents": [{"Key": key}]}]
        client.delete_objects.return_value = {}
        with patch("utils.guest_storage.get_s3_client", return_value=client):
            self.assertEqual(1, cleanup_expired_guests())
        pager.paginate.assert_called_once_with(Bucket="test-archigen-private", Prefix=f"guest-projects/{owner}/")
        self.assertEqual([], self.db["projects"].rows)
        self.assertIsNotNone(self.db["users"].find_one({"_id": other}))
