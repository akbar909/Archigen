"""Private model delivery and expiration for guest-owned projects."""

import datetime as dt
import os
import re

from config import AWS_S3_BUCKET, BLENDER_TIMEOUT_SECONDS
from utils.db import designs_collection, projects_collection, users_collection, versions_collection
from utils.guest_sessions import GuestError, guest_sessions
from utils.s3_storage import generate_presigned_url, get_s3_client


def private_guest_bucket():
    bucket = os.getenv("GUEST_S3_BUCKET", "").strip()
    if not bucket or bucket == AWS_S3_BUCKET:
        raise GuestError("Guest 3D storage requires a dedicated private S3 bucket.", 503)
    return bucket


def guest_model_url(key, owner):
    if not re.fullmatch(rf"guest-projects/{re.escape(str(owner))}/[A-Za-z0-9][A-Za-z0-9_.-]*\.glb", key):
        return None
    try:
        bucket = private_guest_bucket()
    except GuestError:
        return None
    return generate_presigned_url(key, expires_in=900, bucket=bucket)


def cleanup_expired_guests():
    # Give already-started requests and Blender uploads time to finish.
    cutoff = dt.datetime.utcnow() - dt.timedelta(seconds=max(900, BLENDER_TIMEOUT_SECONDS + 120))
    sessions = guest_sessions()
    cleaned = 0
    for session in sessions.find({"expires_at": {"$lte": cutoff}}).limit(200):
        owner = session["_id"]
        if users_collection().find_one({"_id": owner}, {"_id": 1}):
            sessions.delete_one({"_id": owner})
            continue
        if session.get("usage", {}).get("builds", 0):
            client = get_s3_client()
            if client is None:
                raise GuestError("Guest cleanup requires S3 access.", 503)
            bucket = private_guest_bucket()
            prefix = f"guest-projects/{owner}/"
            for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
                objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
                if objects:
                    result = client.delete_objects(Bucket=bucket, Delete={"Objects": objects})
                    if result.get("Errors"):
                        raise GuestError("Some guest objects could not be deleted. Retry cleanup.", 503)
        for collection in (versions_collection(), projects_collection(), designs_collection()):
            collection.delete_many({"user_id": owner})
        sessions.delete_one({"_id": owner})
        cleaned += 1
    return cleaned
