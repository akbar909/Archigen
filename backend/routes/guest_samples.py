"""Approved sample originals and editable workspace copies."""

import datetime as dt
import hashlib
import json
from pathlib import Path

from bson import ObjectId
from flask import Blueprint, jsonify, request, send_file, url_for

from utils.db import projects_collection, versions_collection
from utils.middleware import require_auth


guest_samples_bp = Blueprint("guest_samples", __name__)
_ROOT = Path(__file__).resolve().parents[2] / "images" / "projects"
_SAMPLES = {
    "single-storey": "test_1_single_storey",
    "double-storey": "test_2_two_storey",
}
SHOWCASE_MODEL_PREFIX = "sample-model-v4:"
RETIRED_SHOWCASE_MODEL_PREFIX = ("sample-model-v2:", "sample-model-v3:")


def sample_model_url(value):
    showcase = value.startswith(SHOWCASE_MODEL_PREFIX)
    slug = value.removeprefix(SHOWCASE_MODEL_PREFIX if showcase else "sample-model:")
    if slug not in _SAMPLES:
        return None
    # Local development uses the Flask HTTP server; deployed API links use TLS.
    local = request.host.split(":")[0] in {"localhost", "127.0.0.1"}
    endpoint = "guest_samples.showcase_model" if showcase else "guest_samples.sample_model"
    return url_for(endpoint, slug=slug, _external=True, _scheme=request.scheme if local else "https")


@guest_samples_bp.get("/guest/samples/<slug>/model.glb")
def sample_model(slug):
    if slug not in _SAMPLES:
        return jsonify({"error": "Sample not found"}), 404
    return _send_model(_ROOT / _SAMPLES[slug] / "model.glb")


@guest_samples_bp.get("/guest/samples/<slug>/showcase-v4.glb")
def showcase_model(slug):
    if slug not in _SAMPLES:
        return jsonify({"error": "Sample not found"}), 404
    return _send_model(_showcase_path(slug) / "model.glb")


def _showcase_path(slug):
    return _ROOT / f"guest_{slug.replace('-', '_')}"


def _send_model(path):
    if not path.is_file():
        return jsonify({"error": "Sample model is unavailable"}), 503
    return send_file(path, mimetype="model/gltf-binary", conditional=True, max_age=3600)


def _sample_design(slug):
    root = _showcase_path(slug)
    if not (root / "design.json").is_file() or not (root / "model.glb").is_file():
        return None
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    design.pop("glb_url", None)
    design.pop("model_url", None)
    design["layout_approved"] = True
    return design


@guest_samples_bp.get("/guest/samples/<slug>")
@require_auth
def preview_sample(slug):
    if request.user.get("kind") != "guest" or slug not in _SAMPLES:
        return jsonify({"error": "Sample not found"}), 404
    design = _sample_design(slug)
    if design is None:
        return jsonify({"error": "Sample is temporarily unavailable."}), 503
    design["glb_url"] = sample_model_url(f"{SHOWCASE_MODEL_PREFIX}{slug}")
    return jsonify({"name": design["project"]["name"], "design": design})


@guest_samples_bp.post("/guest/samples/<slug>/open")
@require_auth
def open_sample(slug):
    if request.user.get("kind") != "guest" or slug not in _SAMPLES:
        return jsonify({"error": "Sample not found"}), 404
    design = _sample_design(slug)
    if design is None:
        return jsonify({"error": "Sample is temporarily unavailable."}), 503
    name = design["project"]["name"]
    owner = request.user["_id"]
    model_reference = f"{SHOWCASE_MODEL_PREFIX}{slug}"
    project_id = ObjectId(hashlib.sha256(f"{model_reference}:{owner}".encode()).digest()[:12])
    version_id = ObjectId(hashlib.sha256(f"{model_reference}:{owner}:initial".encode()).digest()[:12])
    now = dt.datetime.utcnow()
    style = design.get("project", {}).get("style", "modern")
    projects_collection().update_one({"_id": project_id, "user_id": owner}, {"$setOnInsert": {
        "name": name, "style": style, "created_at": now, "updated_at": now, "version_count": 1,
    }}, upsert=True)
    versions_collection().update_one({"_id": version_id, "project_id": project_id, "user_id": owner},
                                     {"$setOnInsert": {
        "version_num": 1, "created_at": now, "prompt": name, "style": style,
        "design": design, "layout_approved": True, "glb_url": model_reference,
    }}, upsert=True)
    latest = versions_collection().find_one({"project_id": project_id, "user_id": owner}, sort=[("version_num", -1)])
    return jsonify({"success": True, "project_id": str(project_id), "version_id": str(latest["_id"])})
