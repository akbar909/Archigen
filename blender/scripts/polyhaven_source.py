"""Provider access, residential allowlist and bounded, verified downloads."""
import hashlib
import json
import re
import struct
from pathlib import PurePosixPath
from urllib.parse import urlsplit

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

HTTP = requests.Session()
HTTP.headers["User-Agent"] = "Archigen-Asset-Importer/1.0"
HTTP.mount("https://", HTTPAdapter(max_retries=Retry(
    total=3, backoff_factor=.6, status_forcelist=(429, 500, 502, 503, 504))))
# Regex, Archigen category, room, path relative to assets.
RULES = [
    ("sofa|couch", "sofa", "living_room", "furniture/living_room/sofas"),
    ("armchair|arm chair|lounge chair", "armchair", "living_room", "furniture/living_room/armchairs"),
    ("dining chair", "dining_chair", "dining_room", "furniture/dining_room/dining_chairs"),
    ("dining table", "dining_table", "dining_room", "furniture/dining_room/dining_tables"),
    ("coffee table", "coffee_table", "living_room", "furniture/living_room/coffee_tables"),
    ("side table", "side_table", "living_room", "furniture/living_room/side_tables"),
    ("nightstand|bedside table", "nightstand", "bedroom", "furniture/bedroom/nightstands"),
    ("bed", "bed", "bedroom", "furniture/bedroom/beds"),
    ("wardrobe", "wardrobe", "bedroom", "furniture/bedroom/wardrobes"),
    ("dresser", "dresser", "bedroom", "furniture/bedroom/dressers"),
    ("desk(?! lamp| chair| fan| clock)", "desk", "home_office", "furniture/home_office/desks"),
    ("office chair", "office_chair", "home_office", "furniture/home_office/office_chairs"),
    ("bookshelf|bookcase", "bookshelf", "general", "furniture/home_office/bookshelves"),
    ("floor lamp", "floor_lamp", "general", "lighting/floor_lamps"),
    ("ceiling lamp|hanging light|hanging industrial lamp", "ceiling_light", "general", "lighting/ceiling_lights"),
    ("desk lamp|table lamp", "table_lamp", "general", "lighting/table_lamps"),
    ("potted plant", "plant", "general", "decorations/plants_greenery"),
    ("bar chair|bar stool", "bar_stool", "kitchen", "furniture/kitchen/bar_stools"),
    ("refrigerator", "refrigerator", "kitchen", "appliances/kitchen"),
    ("toilet(?! paper| brush| roll| seat)", "toilet", "bathroom", "furniture/bathroom/toilets"),
    ("bathtub", "bathtub", "bathroom", "furniture/bathroom/bathtubs"),
    ("outdoor chair|outdoor table|picnic table", "outdoor", "outdoor", "furniture/outdoor/dining"),
    ("planter box|planter pot", "outdoor", "outdoor", "furniture/outdoor/planters"),
]


def request(url, cap, *, hosts):
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname not in hosts:
        raise ValueError("Unexpected provider URL")
    with HTTP.get(url, stream=True, timeout=(10, 45), allow_redirects=False) as response:
        response.raise_for_status()
        if response.status_code != 200:
            raise ValueError(f"Unexpected status {response.status_code}")
        data = bytearray()
        for chunk in response.iter_content(65536):
            if len(data) + len(chunk) > cap:
                raise ValueError("Download exceeds budget")
            data.extend(chunk)
        return bytes(data)


def api(path):
    return json.loads(request("https://api.polyhaven.com/" + path, 16000000,
                              hosts={"api.polyhaven.com"}))


def download(info):
    data = request(info["url"], min(info["size"], 32000000),
                   hosts={"dl.polyhaven.org", "dl.polyhaven.com"})
    if len(data) != info["size"] or hashlib.md5(data).hexdigest() != info["md5"]:
        raise ValueError("Poly Haven checksum mismatch")
    return data


def classify(item, textures):
    name = item["name"].lower().replace("_", " ")
    tags = set(item.get("categories", []))
    if re.search(r"\b(broken|rusty|damaged|debris|mud|moss|snow|cracked|dirty|ruined|rotten|set|"
                 r"aerial|asphalt|asbestos|muddy|mossy|worn|old|graffiti|rubble|rocky|industrial waste|"
                 r"sand|dirt|rusted|rust|decayed|weathered|frame|grunge|grungy|forest|leaves)\b", name):
        return
    if textures:
        if tags & {"grass", "paving", "pavement", "cobblestone", "paving stones"} or re.search(r"\b(grass|pavers|paving)\b", name):
            yield "ground", "general", "textures/grounds"
        elif re.search(r"\b(wall|walls|wallpaper|brick|bricks|plaster|cladding|facade)\b", name):
            yield "wall", "general", "textures/walls"
        elif tags & {"floor", "tiles", "marble", "wood floor", "wood flooring"} and re.search(
                r"\b(wood|wooden|parquet|oak|planks|marble|ceramic|granite|terrazzo|tiles|floor|flooring|laminate)\b", name):
            yield "floor", "general", "textures/floors"
        elif tags & {"wall", "brick", "plaster", "bricks"} and re.search(r"\b(concrete|paint|stucco|panel|panels)\b", name):
            yield "wall", "general", "textures/walls"
        return
    if (item.get("polycount") or 0) > 150000:
        return
    for pattern, category, room, folder in RULES:
        if re.search(r"\b(" + pattern + r")\b", name):
            yield category, room, folder
            return


def discover(textures=False):
    for key, item in api("assets?t=" + ("textures" if textures else "models")).items():
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            continue
        for category, room, folder in classify(item, textures):
            ident = "ph_" + key.lower() + ("_" + category if textures else "")
            tags = item.get("tags", [])
            words = set(re.findall("[a-z]+", (" ".join(tags) + " " + item["name"] + " " +
                                                (item.get("description") or "")).lower()))
            yield dict(id=ident, provider_id=key, category=category, room=room, folder=folder,
                       name=item["name"], author=", ".join(item.get("authors", {})),
                       source="Poly Haven", source_url="https://polyhaven.com/a/" + key,
                       license="CC0", tags=tags, kind="texture" if textures else "model",
                       style=sorted(words & {"modern", "vintage", "classic", "traditional",
                                             "industrial", "minimalist", "contemporary"}),
                       thumbnail_url=item.get("thumbnail_url", ""), polycount=item.get("polycount"))


def prepare_gltf(folder, info):
    includes = info["include"]
    if len(includes) > 64 or info["size"] + sum(i["size"] for i in includes.values()) > 48000000:
        raise ValueError("Source exceeds budget")
    data = download(info)
    doc = json.loads(data)
    if doc.get("extensionsRequired") or doc.get("animations") or doc.get("skins"):
        raise ValueError("Only static, uncompressed glTF is supported")
    # Only materialize relative, declared dependencies. Reject extension-provided URIs.
    refs = [node["uri"] for group in ("buffers", "images") for node in doc.get(group, []) if "uri" in node]
    def count_uris(value):
        if isinstance(value, dict):
            return int("uri" in value) + sum(map(count_uris, value.values()))
        return sum(map(count_uris, value)) if isinstance(value, list) else 0
    if count_uris(doc) != len(refs) or not refs:
        raise ValueError("Unexpected glTF dependencies")
    for ref in set(refs):
        if not re.fullmatch(r"[\w./-]+\.(bin|jpg|jpeg|png)", ref, re.I) or ref.startswith("/") or ".." in PurePosixPath(ref).parts:
            raise ValueError("Unsafe glTF reference")
        dest = folder / ref
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(download(includes[ref]))
    (folder / "model.gltf").write_bytes(data)


def validate_glb(data, limit):
    magic, version, length, size, kind = struct.unpack_from("<4sIII4s", data)
    if (magic, version, length, kind) != (b"glTF", 2, len(data), b"JSON"):
        raise ValueError("Invalid GLB")
    doc = json.loads(data[20:20+size])
    if any("uri" in node for group in ("buffers", "images") for node in doc.get(group, [])):
        raise ValueError("External references in GLB")
    if not doc.get("images") or not doc.get("materials"):
        raise ValueError("Expected a textured asset")
    triangles = sum(doc["accessors"][p["indices"]]["count"] // 3
                    for mesh in doc["meshes"] for p in mesh["primitives"])
    if not 0 < triangles <= limit:
        raise ValueError(f"Triangle budget failed: {triangles}")
    return triangles
