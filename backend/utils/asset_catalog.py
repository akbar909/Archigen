"""Browser-ready catalog of the assets synchronized to the ArchGen S3 bucket."""

from __future__ import annotations

import json
import hashlib
import os
import re
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any

from config import AWS_S3_BUCKET, AWS_S3_PUBLIC_BASE_URL
from utils.s3_storage import generate_presigned_url, get_s3_client


BACKEND_ROOT = Path(__file__).resolve().parents[1]
BLENDER_ROOT = BACKEND_ROOT.parent / "blender"
ASSET_ROOT = BLENDER_ROOT / "assets"
METADATA_ROOT = BLENDER_ROOT / "metadata"
# Browser swaps must be self-contained. Standalone .gltf files can reference
# sibling buffers/textures that do not inherit the parent object's signed URL.
MODEL_EXTENSIONS = {".glb"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
_INVENTORY_TTL_SECONDS = 60
_FAILURE_RETRY_SECONDS = 60
_inventory_lock = Lock()
_inventory_keys: list[str] = []
_inventory_refresh_at = 0.0
RETIRED_ASSET_IDS = {"wall_art_01"}
FREESTANDING_SINK_ID = "sink_001_kitchen"
FREESTANDING_SINK_PATH = "furniture/kitchen/sink_001.glb"
RETIRED_SINK_PATH = "furniture/bathroom/vanities/sink_001.glb"
_LEGACY_SINK_IDS = {"sink_001", "bathroom_sink_001", "kitchen_sink_001"}


def _furniture_containers(design: dict[str, Any]):
    containers = []
    exterior = design.get("exterior")
    if isinstance(exterior, dict):
        containers.append((exterior, "assets"))
    for parent in [design, *(design.get("floors") or [])]:
        if not isinstance(parent, dict):
            continue
        containers.append((parent, "furniture"))
        containers.extend((room, "furniture") for room in (parent.get("rooms") or []) if isinstance(room, dict))
    return containers


def _asset_stem(value: Any) -> str:
    return Path(str(value or "").replace("\\", "/").split("?", 1)[0]).stem.lower()


def replace_legacy_sinks(design: dict[str, Any]) -> None:
    for container, key in _furniture_containers(design):
        items = container.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            legacy_id = any(_asset_stem(item.get(field)) in _LEGACY_SINK_IDS for field in ("asset_id", "model_id", "asset"))
            retired_path = any(
                str(item.get(field) or "").replace("\\", "/").split("?", 1)[0].lower().endswith(
                    (f"/{RETIRED_SINK_PATH}", "/bathroom__sink_001.glb")
                ) for field in ("s3_key", "model_path")
            )
            if not (legacy_id or retired_path):
                continue
            item.update(asset_id=FREESTANDING_SINK_ID, model_id=FREESTANDING_SINK_ID,
                        s3_key=f"assets/{FREESTANDING_SINK_PATH}", model_path="/models/kitchen__sink_001.glb")
            if _asset_stem(item.get("asset")) in _LEGACY_SINK_IDS:
                item["asset"] = "sink"
            for field in ("canonical_yaw_offset_deg", "canonical_pitch_offset_deg", "mounting"):
                item.pop(field, None)


def remove_retired_furniture(design: dict[str, Any]) -> list[str]:
    """Strip retired catalog models from old drafts and mark their baked nodes hidden."""
    removed = set()
    for container, key in _furniture_containers(design):
        items = container.get(key)
        if not isinstance(items, list):
            continue
        keep = []
        for item in items:
            if isinstance(item, dict) and any(
                _asset_stem(item.get(field)) in RETIRED_ASSET_IDS
                for field in ("asset_id", "model_id", "s3_key", "model_path", "asset")
            ):
                if item.get("id"):
                    removed.add(str(item["id"]))
            else:
                keep.append(item)
        if len(keep) != len(items):
            container[key] = keep
    if removed:
        design["deleted_furniture_ids"] = sorted({str(id) for id in design.get("deleted_furniture_ids", [])} | removed)
    return sorted(removed)


@lru_cache(maxsize=256)
def _texture_hash(path: str, modified: int, size: int) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _local_texture_hash(relative: str) -> str | None:
    path = (ASSET_ROOT / relative).resolve()
    if not path.is_relative_to(ASSET_ROOT.resolve()):
        return None
    try:
        stat = path.stat()
        return _texture_hash(str(path), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return None


def _friendly_name(value: str) -> str:
    return " ".join(part.capitalize() for part in value.replace("-", "_").split("_") if part)


def _classification(relative_key: str) -> tuple[str, str]:
    key = relative_key.lower().replace("\\", "/")
    if 'curtains_blinds/' in key:
        return 'curtain', 'curtain'
    if key.startswith(('architecture/windows/', 'windows/')):
        return 'window', 'window'
    if key.startswith(('architecture/doors/', 'doors/', 'architecture/gates/', 'gates/')):
        return 'door', 'door'
    if 'architecture/ceilings/' in key or 'lighting/ceiling_lights/' in key:
        return 'ceiling_asset', 'ceiling_light'
    if 'roof' in key and key.endswith('.glb'):
        return 'roof_asset', 'roof'
    if key.startswith("textures/walls/"):
        return "wall_finish", "wall"
    if key.startswith("textures/floors/"):
        return "floor_finish", "floor"
    if key.startswith("textures/grounds/"):
        return "ground_finish", "ground"
    if "architecture/walls/designs/" in key:
        return "wall_panel", "wall_panel"
    if any(token in key for token in (
        "decorations/wall_art/", "decorations/mirrors/", "decorations/clocks/",
        "lighting/wall_sconces/",
    )):
        return "wall_decor", "wall_decor"
    if "decorations/carpets_rugs/" in key:
        return "floor_overlay", "rug"
    if key.startswith("furniture/outdoor/"):
        return "ground_decor", "outdoor"
    if key.startswith("decorations/plants_greenery/ph_"):
        return "furniture", "plant"
    if key.startswith("lighting/table_lamps/ph_"):
        return "furniture", "table_lamp"

    mappings = (
        ("dining_chairs/", "dining_chair"), ("dining_tables/", "dining_table"),
        ("coffee_tables/", "coffee_table"), ("side_tables/", "side_table"),
        ("armchairs/", "armchair"), ("sofas/", "sofa"), ("beds/", "bed"),
        ("nightstands/", "nightstand"), ("wardrobes/", "wardrobe"),
        ("dressers/", "dresser"), ("vanity_tables/", "vanity_table"),
        ("desks/", "desk"), ("office_chairs/", "office_chair"),
        ("bookshelves/", "bookshelf"), ("tv_units/", "tv_unit"),
        ("islands/", "kitchen_island"), ("cabinets_base/", "kitchen_cabinet"),
        ("bar_stools/", "bar_stool"), ("refrigerator", "refrigerator"),
        ("toilets/", "toilet"), ("bathtubs/", "bathtub"),
        ("showers/", "shower"), ("vanities/", "bathroom_sink"),
        ("floor_lamps/", "floor_lamp"), ("ceiling_lights/", "ceiling_light"),
        ("garage/car", "vehicle"),
    )
    for token, category in mappings:
        if token in key:
            return "furniture", category
    if key.startswith(("furniture/", "appliances/")):
        basename = Path(key).stem
        return "furniture", basename.rsplit("_", 1)[0]
    return "other", "other"


@lru_cache(maxsize=1)
def _metadata_by_id() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    if not METADATA_ROOT.is_dir():
        return result
    for path in METADATA_ROOT.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if payload.get('is_template') or path.name.endswith('.schema.json'):
            continue
        asset_id = str(payload.get("id") or path.stem)
        result[asset_id.lower()] = payload
    return result


@lru_cache(maxsize=1024)
def _published_record(bucket, key):
    # The selective publisher never overwrites an existing ID.
    body = get_s3_client(catalog=True).get_object(Bucket=bucket, Key=key)["Body"]
    try:
        return json.loads(body.read(65536))
    finally:
        body.close()


def _read_import(key, source):
    try:
        if source == "s3":
            return _published_record(AWS_S3_BUCKET, key)
        return json.loads((METADATA_ROOT / Path(key).name).read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[WARN] Unavailable import {key}: {exc}")
        return None


def _imports(keys, source):
    """Expose only complete bundles, never individual PBR helper maps."""
    inventory = set(keys)
    result = {}
    records = [key for key in keys if re.fullmatch(r"assets/metadata/ph_[a-z0-9_-]+\.json", key)]
    if source == "s3" and len(records) > 1:
        with ThreadPoolExecutor(max_workers=6) as pool:
            values = list(pool.map(lambda key: _read_import(key, source), records))
    else:
        values = [_read_import(key, source) for key in records]
    for key, meta in zip(records, values):
        if not isinstance(meta, dict):
            continue
        ident = Path(key).stem
        try:
            if (meta["id"] != ident or meta["source"] != "Poly Haven" or not meta.get("room")
                    or not meta.get("source_url") or meta["kind"] not in {"model", "texture"}):
                continue
            if meta["kind"] == "model":
                main = meta["model_file"]
                files = {main}
                if not main.endswith("/" + ident + ".glb"):
                    continue
                if not all(0 < float(meta[k]) < 12 for k in ("width", "depth", "height")):
                    continue
            else:
                main = meta["texture_file"]
                if not main.endswith("/" + ident + ".jpg"):
                    continue
                files = {main, main[:-4] + "_normal.jpg", main[:-4] + "_roughness.jpg"}
            if files <= inventory and files == set(meta["files"]) and _classification(main[7:])[1] == meta["category"]:
                result[ident] = meta
        except Exception as exc:
            print(f"[WARN] Skipping invalid or unavailable import {ident}: {exc}")
    return result


def _entry(key: str, source: str, imports=None) -> dict[str, Any] | None:
    normalized = key.replace("\\", "/").lstrip("/")
    relative = normalized[len("assets/"):] if normalized.startswith("assets/") else normalized
    if relative.lower() == RETIRED_SINK_PATH:
        return None
    suffix = Path(relative).suffix.lower()
    if suffix not in MODEL_EXTENSIONS | IMAGE_EXTENSIONS:
        return None
    group, category = _classification(relative)
    if group == "other":
        return None
    asset_id = Path(relative).stem
    if relative.lower() == FREESTANDING_SINK_PATH:
        asset_id = FREESTANDING_SINK_ID
    if asset_id.lower() in RETIRED_ASSET_IDS:
        return None
    if asset_id.startswith("ph_"):
        metadata = (imports or {}).get(asset_id)
        if not metadata or key not in metadata["files"]:
            return None
    else:
        metadata = _metadata_by_id().get(asset_id.lower(), {})
    mounting = metadata.get('mounting', {})
    if group == 'wall_decor' and mounting.get('surface') in {'floor', 'tabletop'}:
        group = 'furniture'
        category = 'floor_mirror' if mounting['surface'] == 'floor' else 'table_clock'
    audit = _audit_by_path().get(f'assets/{relative}') or next(
        (v for p, v in _audit_by_path().items() if Path(p).stem.lower() == asset_id.lower()), {})
    defaults = {
        'nightstand': (0.55, 0.5, 0.65), 'side_table': (0.6, 0.6, 0.65),
        'dining_chair': (0.5, 0.55, 0.95), 'curtain': (1.8, 0.25, 2.3),
        'ceiling_light': (1.2, 1.2, 0.65),
        'table_clock': (0.18, 0.12, 0.22), 'floor_mirror': (0.65, 0.4, 1.65),
    }
    fallback = defaults.get(category, (1.0, 0.08 if group.startswith('wall_') else 1.0, 1.0))
    # A number of legacy records mistakenly classify nightstands as beds.
    trusted = metadata if metadata.get('category') == category else {}
    dimensions = {
        "width": float(trusted.get("width") or fallback[0]),
        "depth": float(trusted.get("depth") or fallback[1]),
        "height": float(trusted.get("height") or fallback[2]),
    }
    if 'with_chairs' in asset_id.lower():
        dimensions = {'width': 2.6, 'depth': 2.6, 'height': 1.1}
    raw = audit.get('dimensions', {})
    yaw = float(metadata.get('canonical_yaw_offset_deg') or 0)
    pitch = float(metadata.get('canonical_pitch_offset_deg') or 0)
    if '/fans/' in relative and raw.get('depth', 1) < min(raw.get('height', 0), raw.get('width', 0)) * 0.6:
        pitch = 90
    # Bounding boxes cannot distinguish a decorated front from its blank back,
    # and a projecting lamp can be deeper than it is wide. Use reviewed axes.
    if mounting.get('orientation_verified') and mounting.get('up_axis') == '+y':
        yaw = {'+z': 0, '-z': 180, '+x': -90, '-x': 90}.get(mounting.get('front_axis'), yaw)
    if raw and all(raw.get(k, 0) > 0 for k in dimensions):
        oriented = dict(raw)
        if abs(pitch % 180) > 0.001:
            oriented['height'], oriented['depth'] = raw['depth'], raw['height']
        if abs(yaw % 180) > 0.001:
            oriented['width'], oriented['depth'] = raw['depth'], raw['width']
        factor = min(dimensions[k] / oriented[k] for k in dimensions if k != 'depth' or group not in {'wall_decor', 'wall_panel', 'curtain'})
        dimensions = {k: round(oriented[k] * factor, 5) for k in dimensions}
    return {
        "id": asset_id,
        "asset_id": asset_id,
        "name": metadata.get("name") or _friendly_name(asset_id),
        "group": group,
        "category": category,
        "door_type": ("garage" if any(token in relative.lower() for token in ("garage", "garager", "roller")) else "main_gate" if "gate" in relative.lower() else "entrance" if any(token in relative.lower() for token in ("exterior", "entrance")) else "interior") if group == "door" else None,
        "kind": "model" if suffix in MODEL_EXTENSIONS else "texture",
        "s3_key": f"assets/{relative}",
        "relative_path": relative,
        "dimensions": dimensions,
        "source": source,
        "content_hash": metadata.get("files", {}).get(key) or (
            _local_texture_hash(relative) if suffix in IMAGE_EXTENSIONS else audit.get('sha256')),
        **({"provider": "Poly Haven", "source_url": metadata["source_url"],
            "author": metadata.get("author"), "license": "CC0",
            "room": metadata["room"], "style": metadata.get("style", []),
            "preview": metadata.get("thumbnail_url", "")} if asset_id.startswith("ph_") else {}),
        "canonical_yaw_offset_deg": yaw,
        "canonical_pitch_offset_deg": pitch,
        "mounting": mounting,
        "is_assembly": 'with_chairs' in asset_id.lower(),
    }


@lru_cache(maxsize=1)
def _audit_by_path():
    try:
        report = json.loads((BLENDER_ROOT / 'asset-audit.json').read_text(encoding='utf-8'))
        return {m['path']: m for m in report['models'] if 'error' not in m}
    except (OSError, ValueError, KeyError):
        return {}


def _s3_keys() -> list[str]:
    global _inventory_keys, _inventory_refresh_at
    # Serialize refreshes so concurrent browser requests share one listing.
    with _inventory_lock:
        if monotonic() < _inventory_refresh_at:
            return list(_inventory_keys)
        try:
            client = get_s3_client(catalog=True)
            if not client or not AWS_S3_BUCKET:
                return []
            keys: list[str] = []
            paginator = client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=AWS_S3_BUCKET, Prefix="assets/"):
                keys.extend(
                    str(obj.get("Key")) for obj in page.get("Contents", [])
                    if obj.get("Key") and not str(obj.get("Key")).endswith("/")
                )
        except Exception as exc:
            print(f"[WARN] Failed to list S3 asset catalog; retrying in {_FAILURE_RETRY_SECONDS}s: {exc}")
            _inventory_refresh_at = monotonic() + _FAILURE_RETRY_SECONDS
            return list(_inventory_keys)
        # Only replace a complete inventory; a failed later page must not
        # discard the last known good catalog.
        _inventory_keys = keys
        _inventory_refresh_at = monotonic() + _INVENTORY_TTL_SECONDS
        return list(keys)


def _local_keys() -> list[str]:
    if not ASSET_ROOT.is_dir():
        return []
    return [
        f"assets/{path.relative_to(ASSET_ROOT).as_posix()}"
        for path in ASSET_ROOT.rglob("*") if path.is_file()
    ]


def list_uploaded_assets() -> tuple[list[dict[str, Any]], str]:
    """Return actual S3 inventory, falling back to its synchronized local cache."""
    try:
        keys = [] if os.getenv("ARCHIGEN_LOCAL_ASSETS") == "1" else _s3_keys()
    except Exception as exc:
        print(f"[WARN] Failed to list S3 asset catalog: {exc}")
        keys = []
    source = "s3" if keys else "local_sync"
    if not keys:
        keys = _local_keys()
        keys.extend("assets/metadata/" + p.name for p in METADATA_ROOT.glob("ph_*.json"))
    imports = _imports(keys, source)
    raw_entries = [entry for key in keys if (entry := _entry(key, source, imports))]
    # The repaired arched window is bundled with the app, including deployments
    # whose uploaded inventory still contains the mislabeled castle-door file.
    arch_key = "assets/architecture/windows/arched/arched_window_01.glb"
    raw_entries = [entry for entry in raw_entries if entry["id"].lower() != "arched_window_01"]
    if any(Path(key).stem.lower() == "arched_window_01" for key in keys) and (ASSET_ROOT / "architecture/windows/arched/arched_window_01.glb").is_file():
        arch = _entry(arch_key, "local_sync")
        if arch:
            raw_entries.append(arch)
    # Older uploads include convenience copies such as
    # furniture/dining_room/dining_chair_001.glb alongside the curated
    # dining_chairs/dining_chair_001.glb. Show each uploaded asset identity
    # once and prefer the deeper canonical catalog path.
    unique: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in raw_entries:
        identity = entry.get('content_hash') or entry['id'].lower()
        if entry['kind'] == 'texture':
            identity = (entry['group'], identity)
        current = unique.get(identity)
        prefer = current is None or entry["relative_path"].count("/") > current["relative_path"].count("/")
        if current and entry['kind'] == 'texture':
            prefer = len(entry['id']) < len(current['id'])
            kept, duplicate = (entry, current) if prefer else (current, entry)
            kept['alias_s3_keys'] = sorted(set(kept.get('alias_s3_keys', []) + duplicate.get('alias_s3_keys', []) + [duplicate['s3_key']]))
        if prefer:
            unique[identity] = entry
    entries = list(unique.values())
    entries.sort(key=lambda item: (item["group"], item["category"], item["name"]))
    return entries, source


def select_imported_furniture(design, style):
    """Fill only freshly generated slots, keeping the solver's collision envelope."""
    entries, _ = list_uploaded_assets()
    models = [e for e in entries if e.get("provider") == "Poly Haven" and e["group"] == "furniture"]
    if not models:
        return
    rooms = {r.get("id"): r.get("type") for floor in [design, *(design.get("floors") or [])]
             if isinstance(floor, dict) for r in floor.get("rooms") or [] if isinstance(r, dict)}
    defaults = {"sofa_01_4k", "CoffeeTable_01", "ArmChair_01", "bed_02", "bedside_table_001",
                "wardrobe_modern_01", "refrigerator_001", "toilet_001", "dining_table_001",
                "dining_chair_001", "desk_001", "office_chair_01"}
    for parent, key in _furniture_containers(design):
        if key != "furniture":
            continue
        for item in parent.get(key) or []:
            if not isinstance(item, dict) or any(item.get(k) for k in (
                "client_edited_3d", "s3_key", "model_id", "preferred_id", "wall_mounted", "model_path"
            )) or item.get("placement_hint") in ("user_exact", "wall_exact"):
                continue
            category = item.get("category") or item.get("asset")
            if item.get("asset_id") and item["asset_id"] != category and item["asset_id"] not in defaults:
                continue
            room = rooms.get(item.get("room_id") or item.get("roomId")) or parent.get("type")
            room = {"drawing_room": "living_room", "master_bedroom": "bedroom"}.get(room, room)
            slot = item.get("dimensions") or {}
            scores = []
            for model in models:
                if model["category"] != category or model["room"] not in (room, "general"):
                    continue
                if model["style"] and style not in model["style"]:
                    continue
                try:
                    ratios = [model["dimensions"][k] / float(slot[k]) for k in ("width", "depth", "height")]
                except (KeyError, ValueError, TypeError, ZeroDivisionError):
                    continue
                if not all(.60 <= ratio <= 1.01 for ratio in ratios[:2]) or not .60 <= ratios[2] <= 1.20:
                    continue
                # Stable variety across rooms without moving furniture or changing saved designs.
                tie = hashlib.sha256(f"{room}/{item.get('room_id')}/{model['id']}".encode()).hexdigest()
                scores.append((not model["style"], round(sum(abs(1-r) for r in ratios), 1), tie, model["id"]))
            if scores:
                item["asset_id"] = min(scores)[-1]
                item["s3_key"] = next(m["s3_key"] for m in models if m["id"] == item["asset_id"])


def browser_url(entry: dict[str, Any], local_url: str) -> str:
    if entry.get("source") == "s3":
        # Textures must work even when the CDN behavior only exposes GLB keys.
        if AWS_S3_PUBLIC_BASE_URL and entry.get('kind') != 'texture':
            from urllib.parse import quote
            return f"{AWS_S3_PUBLIC_BASE_URL.rstrip('/')}/{quote(entry['s3_key'].lstrip('/'))}"
        return generate_presigned_url(entry["s3_key"]) or ""
    return local_url

