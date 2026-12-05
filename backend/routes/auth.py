import datetime as dt
import os

import jwt
from flask import Blueprint, jsonify, request
from utils.db import users_collection
from utils.auth import hash_password, verify_password, generate_token
from utils.guest_sessions import GuestError, claim_guest, create_guest_session, guest_sessions, load_guest

auth_bp = Blueprint("auth", __name__)

@auth_bp.post("/auth/guest")
def start_guest():
    # Enable forwarded addresses only behind a proxy that appends trusted
    # client addresses. Never take a client-supplied guest identity.
    hops = max(0, int(os.getenv("GUEST_TRUSTED_PROXY_HOPS", "0")))
    address = request.access_route[-hops] if hops and len(request.access_route) >= hops else request.remote_addr
    return jsonify(create_guest_session(address or "unknown")), 201


@auth_bp.post("/auth/register")
def register():
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    password = data.get("password")
    name = (data.get("name") or "").strip()

    if not email or not password:
        return jsonify({"success": False, "error": "Email and password are required"}), 400

    email = email.lower().strip()
    
    if users_collection().find_one({"email": email}):
        return jsonify({"success": False, "error": "User already exists with this email"}), 409

    hashed_pw = hash_password(password)
    now = dt.datetime.utcnow()
    
    user_doc = {
        "name": name,
        "email": email,
        "password_hash": hashed_pw,
        "created_at": now,
        "role": "user",
    }
    guest = None
    claimed_at = None
    if data.get("keep_guest_projects") is True:
        parts = request.headers.get("Authorization", "").split()
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return jsonify({"error": "An active guest session is required to keep its projects."}), 401
        try:
            guest = load_guest(parts[1])
        except jwt.InvalidTokenError:
            return jsonify({"error": "The guest session expired. Start signup again without claiming guest projects."}), 401
        claimed_at = claim_guest(guest)
        # Existing project, version, and private object ownership is preserved.
        user_doc["_id"] = guest["_id"]
    try:
        result = users_collection().insert_one(user_doc)
    except Exception:
        if guest:
            guest_sessions().update_one({"_id": guest["_id"], "claimed_at": claimed_at},
                                        {"$unset": {"claimed_at": ""}})
        raise
    
    token = generate_token(result.inserted_id, email, name=name)
    return jsonify({
        "success": True,
        "token": token,
        "user": {
            "id": str(result.inserted_id),
            "email": email,
            "name": name,
            "role": "user",
        }
    }), 201

@auth_bp.post("/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    email = data.get("email")
    password = data.get("password")

    if not email or not password:
        return jsonify({"success": False, "error": "Email and password are required"}), 400

    email = email.lower().strip()
    
    user = users_collection().find_one({"email": email})
    if not user:
        return jsonify({"success": False, "error": "Invalid credentials"}), 401

    if not verify_password(password, user["password_hash"]):
        return jsonify({"success": False, "error": "Invalid credentials"}), 401

    name = user.get("name", "")
    token = generate_token(user["_id"], email, name=name)
    return jsonify({
        "success": True,
        "token": token,
        "user": {
            "id": str(user["_id"]),
            "email": email,
            "name": name,
            "role": user.get("role", "user"),
        }
    }), 200
