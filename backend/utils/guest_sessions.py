"""Anonymous principals, usage limits and Blender leases."""

import datetime as dt
import hashlib
import os
import secrets
from functools import lru_cache

import jwt
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

from config import BLENDER_TIMEOUT_SECONDS, JWT_SECRET
from utils.db import get_db


class GuestError(RuntimeError):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def _limit(name, default):
    return max(1, int(os.getenv("GUEST_" + name, default)))


def _secret():
    key = os.getenv("GUEST_JWT_SECRET", "")
    if len(key.encode()) < 32 or key == JWT_SECRET:
        raise GuestError("Guest access is unavailable until secure session signing is configured.", 503)
    return key


def guest_sessions():
    return get_db()["guest_sessions"]


def _guest_filter(guest_id, now):
    return {"_id": guest_id, "expires_at": {"$gt": now}, "claimed_at": None}


@lru_cache(maxsize=1)
def _ensure_rate_expiration():
    get_db()["guest_session_rate"].create_index("expires_at", expireAfterSeconds=0)
    guest_sessions().create_index("expires_at")


def create_guest_session(address):
    key = _secret()
    _ensure_rate_expiration()
    now = dt.datetime.utcnow()
    hour = now.replace(minute=0, second=0, microsecond=0)
    address_hash = hashlib.sha256(f"{key}:{address}".encode()).hexdigest()
    bucket_id = f"{hour.isoformat()}:{address_hash}"
    try:
        get_db()["guest_session_rate"].update_one(
            {"_id": bucket_id, "count": {"$lt": _limit("SESSIONS_PER_IP_HOUR", 10)}},
            {"$inc": {"count": 1}, "$setOnInsert": {"expires_at": hour + dt.timedelta(hours=2)}},
            upsert=True,
        )
    except DuplicateKeyError:
        raise GuestError("Too many guest sessions were started from this network. Try again later.", 429) from None

    expires = now + dt.timedelta(hours=_limit("SESSION_HOURS", 24))
    guest_id = ObjectId()
    jti = secrets.token_urlsafe(24)
    guest_sessions().insert_one({"_id": guest_id, "jti": jti, "created_at": now, "expires_at": expires,
                                 "usage": {"projects": 0, "designs": 0, "improvements": 0, "builds": 0, "versions": 0}})
    token = jwt.encode({"sub": str(guest_id), "kind": "guest", "jti": jti, "aud": "archigen-guest",
                        "iat": now, "exp": expires}, key, algorithm="HS256")
    return {"success": True, "token": token, "user": {
        "id": str(guest_id), "name": "Guest", "role": "guest", "expires_at": expires.isoformat() + "Z",
    }}


def guest_claims(token):
    return jwt.decode(token, _secret(), audience="archigen-guest", algorithms=["HS256"],
                      options={"require": ["sub", "jti", "iat", "exp", "aud", "kind"]})


def load_guest(token):
    claims = guest_claims(token)
    if claims["kind"] != "guest" or not ObjectId.is_valid(claims["sub"]):
        raise jwt.InvalidTokenError("Invalid guest principal")
    query = _guest_filter(ObjectId(claims["sub"]), dt.datetime.utcnow())
    query["jti"] = claims["jti"]
    guest = guest_sessions().find_one(query)
    if not guest:
        raise jwt.InvalidTokenError("Guest session expired or was already claimed")
    return guest


def claim_guest(guest):
    query = _guest_filter(guest["_id"], dt.datetime.utcnow())
    query["jti"] = guest["jti"]
    now = dt.datetime.utcnow()
    if not guest_sessions().update_one(query, {"$set": {"claimed_at": now}}).matched_count:
        raise GuestError("This guest session can no longer be claimed.", 409)
    return now


def reserve_guest_usage(principal, action):
    if not principal or principal.get("kind") != "guest":
        return
    defaults = {"projects": 5, "designs": 5, "improvements": 10, "builds": 5, "versions": 40}
    maximum = _limit(action.upper(), defaults[action])
    field = f"usage.{action}"
    query = {**_guest_filter(principal["_id"], dt.datetime.utcnow()), field: {"$lt": maximum}}
    if not guest_sessions().update_one(query, {"$inc": {field: 1}}).matched_count:
        raise GuestError(f"Guest limit reached for {action} ({maximum} per session). Sign up to continue.", 429)


def acquire_guest_build(principal, lease_id):
    """Reserve one concurrent build per guest and a bounded share of the worker."""
    now = dt.datetime.utcnow()
    until = now + dt.timedelta(seconds=BLENDER_TIMEOUT_SECONDS + 60)
    guest_id = principal["_id"]
    query = {**_guest_filter(guest_id, now), "$or": [{"build_until": None}, {"build_until": {"$lte": now}}]}
    if not guest_sessions().update_one(query, {"$set": {"build_id": lease_id, "build_until": until}}).matched_count:
        raise GuestError("A 3D build is already running for this guest session.", 429)
    slots = get_db()["guest_build_slots"]
    try:
        for slot in range(_limit("CONCURRENT_BUILDS", 2)):
            try:
                slots.update_one({"_id": slot, "$or": [{"until": None}, {"until": {"$lte": now}}]},
                                 {"$set": {"lease_id": lease_id, "until": until}}, upsert=True)
            except DuplicateKeyError:
                continue
            reserve_guest_usage(principal, "builds")
            return
        raise GuestError("Guest 3D builds are busy. Try again shortly.", 429)
    except Exception:
        release_guest_build(guest_id, lease_id)
        raise


def release_guest_build(guest_id, lease_id):
    guest_sessions().update_one({"_id": guest_id, "build_id": lease_id},
                                {"$unset": {"build_id": "", "build_until": ""}})
    get_db()["guest_build_slots"].delete_one({"lease_id": lease_id})
