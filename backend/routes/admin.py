"""
admin.py
========
Admin API blueprint for user management, project oversight, and system health.
All routes require admin role via the require_admin decorator.
"""

from flask import Blueprint, jsonify, request
from bson import ObjectId
from routes.chat import _serialize_project, _serialize_version
from utils.admin import require_admin
from utils.db import users_collection, projects_collection, designs_collection, versions_collection

admin_bp = Blueprint("admin", __name__)


def _pagination():
    page = int(request.args.get("page", 1))
    limit = int(request.args.get("limit", 10))
    if page < 1 or not 1 <= limit <= 100 or (page - 1) * limit > 2**63 - 1:
        raise ValueError("Invalid pagination")
    return page, limit


# ─── Users ───────────────────────────────────────────────────────────────────

@admin_bp.get("/admin/users")
@require_admin
def list_users():
    """List all users with pagination."""
    try:
        page, limit = _pagination()
    except ValueError:
        return jsonify({"success": False, "error": "Invalid page or limit"}), 400

    skip = (page - 1) * limit
    collection = users_collection()
    users = collection.find({}, {"password_hash": 0}).sort(
        [("created_at", -1), ("_id", -1)]
    ).skip(skip).limit(limit)
    total = collection.count_documents({})

    return jsonify({
        "success": True,
        "users": [
            {
                "id": str(u["_id"]),
                "email": u.get("email", ""),
                "name": u.get("name", ""),
                "role": u.get("role", "user"),
                "created_at": u.get("created_at"),
            }
            for u in users
        ],
        "total": total,
        "page": page,
        "limit": limit,
    }), 200


@admin_bp.get("/admin/users/<user_id>")
@require_admin
def get_user(user_id):
    """Get a single user by ID."""
    try:
        user = users_collection().find_one({"_id": ObjectId(user_id)}, {"password_hash": 0})
    except Exception:
        return jsonify({"success": False, "error": "Invalid user ID"}), 400

    if not user:
        return jsonify({"success": False, "error": "User not found"}), 404

    return jsonify({
        "success": True,
        "user": {
            "id": str(user["_id"]),
            "email": user.get("email", ""),
            "name": user.get("name", ""),
            "role": user.get("role", "user"),
            "created_at": user.get("created_at"),
        },
    }), 200


@admin_bp.patch("/admin/users/<user_id>/role")
@require_admin
def update_user_role(user_id):
    """Update a user's role (admin or user)."""
    data = request.get_json(silent=True) or {}
    new_role = data.get("role")

    if new_role not in ("admin", "user"):
        return jsonify({"success": False, "error": "Role must be 'admin' or 'user'"}), 400

    try:
        target_oid = ObjectId(user_id)
    except Exception:
        return jsonify({"success": False, "error": "Invalid user ID"}), 400

    # Prevent self-demotion
    current_user = getattr(request, "current_user", None)
    if current_user and current_user.get("id") == user_id and new_role != "admin":
        return jsonify({"success": False, "error": "Cannot demote yourself"}), 400

    result = users_collection().update_one(
        {"_id": target_oid},
        {"$set": {"role": new_role}},
    )

    if result.matched_count == 0:
        return jsonify({"success": False, "error": "User not found"}), 404

    return jsonify({
        "success": True,
        "user_id": user_id,
        "role": new_role,
    }), 200


@admin_bp.delete("/admin/users/<user_id>")
@require_admin
def delete_user(user_id):
    """Delete a user (cannot delete self)."""
    try:
        target_oid = ObjectId(user_id)
    except Exception:
        return jsonify({"success": False, "error": "Invalid user ID"}), 400

    current_user = getattr(request, "current_user", None)
    if current_user and current_user.get("id") == user_id:
        return jsonify({"success": False, "error": "Cannot delete yourself"}), 400

    result = users_collection().delete_one({"_id": target_oid})
    if result.deleted_count == 0:
        return jsonify({"success": False, "error": "User not found"}), 404

    return jsonify({"success": True, "message": "User deleted"}), 200


# ─── Projects ────────────────────────────────────────────────────────────────

@admin_bp.get("/admin/projects")
@require_admin
def list_all_projects():
    """List projects across all users with pagination."""
    try:
        page, limit = _pagination()
    except ValueError:
        return jsonify({"success": False, "error": "Invalid page or limit"}), 400

    collection = projects_collection()
    projects = collection.find({}).sort(
        [("updated_at", -1), ("created_at", -1), ("_id", -1)]
    ).skip((page - 1) * limit).limit(limit)
    return jsonify({
        "success": True,
        "projects": [
            {
                "id": str(p["_id"]),
                "name": p.get("name", "Untitled Project"),
                "style": p.get("style", "modern"),
                "user_id": str(p.get("user_id", "")),
                "version_count": p.get("version_count", 0),
                "created_at": p.get("created_at"),
                "updated_at": p.get("updated_at"),
            }
            for p in projects
        ],
        "total": collection.count_documents({}),
        "page": page,
        "limit": limit,
    }), 200


@admin_bp.get("/admin/projects/<project_id>")
@require_admin
def get_project(project_id):
    """Return an admin project preview and its available versions."""
    version_id = request.args.get("version_id")
    if not ObjectId.is_valid(project_id) or (
        version_id is not None and not ObjectId.is_valid(version_id)
    ):
        return jsonify({"success": False, "error": "Invalid project or version ID"}), 400

    project_oid = ObjectId(project_id)
    project = projects_collection().find_one({"_id": project_oid})
    if project is None:
        return jsonify({"success": False, "error": "Project not found"}), 404

    scope = {"project_id": project_oid, "user_id": project.get("user_id")}
    versions = versions_collection().find(
        scope, {"version_num": 1},
    ).sort("version_num", -1)
    summaries = [
        {"id": str(version["_id"]), "version_num": version.get("version_num", 1)}
        for version in versions
    ]
    selected_id = version_id or (summaries[0]["id"] if summaries else None)
    selected = None
    if selected_id:
        selected = versions_collection().find_one({**scope, "_id": ObjectId(selected_id)})
        if selected is None and version_id is not None:
            return jsonify({"success": False, "error": "Version not found"}), 404

    return jsonify({
        "project": {**_serialize_project(project), "user_id": str(project.get("user_id", ""))},
        "versions": summaries,
        "version": _serialize_version(selected) if selected else None,
    })


@admin_bp.delete("/admin/projects/<project_id>")
@require_admin
def delete_project(project_id):
    """Delete any project."""
    try:
        target_oid = ObjectId(project_id)
    except Exception:
        return jsonify({"success": False, "error": "Invalid project ID"}), 400

    result = projects_collection().delete_one({"_id": target_oid})
    if result.deleted_count == 0:
        return jsonify({"success": False, "error": "Project not found"}), 404

    return jsonify({"success": True, "message": "Project deleted"}), 200


# ─── Stats ───────────────────────────────────────────────────────────────────

@admin_bp.get("/admin/stats")
@require_admin
def get_stats():
    """Get system statistics."""
    return jsonify({
        "success": True,
        "stats": {
            "users": users_collection().count_documents({}),
            "admins": users_collection().count_documents({"role": "admin"}),
            "projects": projects_collection().count_documents({}),
            "designs": designs_collection().count_documents({}),
            "versions": versions_collection().count_documents({}),
        },
    }), 200


# ─── Health ──────────────────────────────────────────────────────────────────

@admin_bp.get("/admin/health")
@require_admin
def health_check():
    """System health check."""
    checks = {}

    # Database ping
    try:
        from utils.db import get_db
        get_db().command("ping")
        checks["database"] = {"status": "healthy"}
    except Exception as e:
        checks["database"] = {"status": "unhealthy", "error": str(e)}

    return jsonify({
        "success": True,
        "status": "healthy" if all(c.get("status") == "healthy" for c in checks.values()) else "degraded",
        "checks": checks,
    }), 200
