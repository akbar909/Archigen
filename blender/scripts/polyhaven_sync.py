"""Publish only requested bundles. Metadata is the commit marker."""
import json
import os
import re
import tempfile
from pathlib import Path

ID = re.compile(r"ph_[a-z0-9_-]+")


def files_for(meta):
    ident = meta["id"]
    if not ID.fullmatch(ident):
        raise ValueError("Invalid Poly Haven ID")
    main = meta["model_file"] if meta["kind"] == "model" else meta["texture_file"]
    if not re.fullmatch(r"assets/(?:[a-z0-9_]+/)+" + ident + r"\.(glb|jpg)", main):
        raise ValueError("Unexpected bundle path")
    if meta["kind"] == "model":
        if not main.endswith(".glb") or main.startswith("assets/textures/"):
            raise ValueError("Invalid model")
        return [main]
    if not main.startswith("assets/textures/") or not main.endswith(".jpg"):
        raise ValueError("Invalid texture")
    return [main, main[:-4] + "_normal.jpg", main[:-4] + "_roughness.jpg"]


def verify(root, meta):
    from sync_s3_assets import _file_digest
    keys = files_for(meta)
    if meta.get("source") != "Poly Haven" or set(meta["files"]) != set(keys):
        raise ValueError("Invalid import manifest")
    for key in keys:
        path = root / key
        if not path.resolve().is_relative_to(root.resolve()) or _file_digest(str(path)) != meta["files"][key]:
            raise ValueError(f"Missing or modified file: {key}")


def publish(root, ids, client, bucket, dry_run=False):
    from sync_s3_assets import _file_digest, _head_object, _local_matches_remote
    from mimetypes import guess_type
    changes = {}
    for ident in ids:
        if not ID.fullmatch(ident):
            raise ValueError("Invalid asset ID")
        record = root / "metadata" / (ident + ".json")
        if not record.resolve().is_relative_to(root.resolve()) or record.stat().st_size > 65536:
            raise ValueError("Invalid metadata path or size")
        meta = json.loads(record.read_text(encoding="utf-8"))
        if meta["id"] != ident:
            raise ValueError("Metadata identity mismatch")
        verify(root, meta)
        for key in files_for(meta) + ["assets/metadata/" + record.name]:
            path = record if key.startswith("assets/metadata/") else root / key
            head = _head_object(client, bucket, key)
            if _local_matches_remote(str(path), head):
                print("Unchanged", key)
            elif head:
                raise ValueError(f"Cloud conflict at {key}. Use a new version ID.")
            else:
                changes[key] = path
    for key, path in changes.items():
        print("Would publish" if dry_run else "Publishing", key)
        if dry_run:
            continue
        digest = _file_digest(str(path))
        client.put_object(Bucket=bucket, Key=key, Body=path.read_bytes(),
                          Metadata={"sha256": digest}, IfNoneMatch="*",
                          ContentType="model/gltf-binary" if key.endswith(".glb") else guess_type(key)[0])
        if not _local_matches_remote(str(path), _head_object(client, bucket, key)):
            raise IOError(f"Upload verification failed: {key}")
    return len(changes)


def install(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as tmp:
        tmp.write(data)
    try:
        # Hard link creates a complete file without replacing a concurrent import.
        os.link(tmp.name, path)
    except FileExistsError:
        if path.read_bytes() != data:
            raise ValueError(f"Local conflict at {path}")
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def sync_worker(client, bucket, root, layout):
    """Fetch metadata and files only for IDs referenced by this job."""
    import hashlib
    wanted = set()

    def scan(node):
        if isinstance(node, dict):
            for field, value in node.items():
                if isinstance(value, str) and field in {"asset_id", "preferred_id", "model_id", "asset", "s3_key"}:
                    ident = Path(value).stem.lower()
                    if ID.fullmatch(ident):
                        wanted.add(ident)
                elif isinstance(value, (list, dict)):
                    scan(value)
        elif isinstance(node, list):
            for value in node:
                scan(value)

    scan(layout)
    for ident in sorted(wanted):
        key = "assets/metadata/" + ident + ".json"
        dest = root / "metadata" / Path(key).name
        data = dest.read_bytes() if dest.exists() else client.get_object(Bucket=bucket, Key=key)["Body"].read(65536)
        meta = json.loads(data)
        if meta["id"] != ident:
            raise ValueError("Mismatched metadata ID")
        for name in files_for(meta):
            path = root / name
            content = path.read_bytes() if path.exists() else client.get_object(
                Bucket=bucket, Key=name)["Body"].read(32000001)
            if hashlib.sha256(content).hexdigest() != meta["files"][name]:
                raise ValueError(f"Asset checksum failed for {name}")
            if not path.exists():
                install(path, content)
        if not dest.exists():
            install(dest, data)
