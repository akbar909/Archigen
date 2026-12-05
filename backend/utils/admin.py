"""
admin.py
========
Role-based access control middleware for admin routes.
"""

from functools import wraps
from flask import jsonify, request
from utils.db import users_collection
from utils.auth import decode_token


def require_admin(f):
    """
    Decorator that requires the authenticated user to have admin role.
    Expects Authorization: Bearer <jwt_token> header.
    """

    @wraps(f)
    def decorated(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"success": False, "error": "Missing or invalid authorization header"}), 401

        token = auth_header.split(" ", 1)[1]
        try:
            payload = decode_token(token)
        except Exception:
            return jsonify({"success": False, "error": "Invalid or expired token"}), 401

        user_id = payload.get("user_id") or payload.get("sub")
        if not user_id:
            return jsonify({"success": False, "error": "Token missing user identity"}), 401

        from bson import ObjectId
        try:
            user = users_collection().find_one({"_id": ObjectId(user_id)})
        except Exception:
            return jsonify({"success": False, "error": "Invalid user ID format"}), 400

        if not user:
            return jsonify({"success": False, "error": "User not found"}), 404

        if user.get("role") != "admin":
            return jsonify({"success": False, "error": "Admin access required"}), 403

        # Attach user info to request for downstream use
        request.current_user = {
            "id": str(user["_id"]),
            "email": user.get("email", ""),
            "name": user.get("name", ""),
            "role": user.get("role", "user"),
        }

        return f(*args, **kwargs)

    return decorated