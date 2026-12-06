"""Encode embedded GLB textures while keeping mesh data and scene metadata intact."""

import json
import os
import struct
import subprocess
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path


BASIS_EXTENSION = "KHR_texture_basisu"
KTX2_MAGIC = b"\xabKTX 20\xbb\r\n\x1a\n"
COLOR_SLOTS = {
    "baseColorTexture", "emissiveTexture", "diffuseTexture",
    "specularGlossinessTexture", "sheenColorTexture", "specularColorTexture",
}


def _fields(value):
    """Yield fields from a glTF object and its nested structures."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield key, child
            yield from _fields(child)
    elif isinstance(value, list):
        for child in value:
            yield from _fields(child)


def _encode_texture(encoder, directory, data, mime_type, color, timeout):
    source = directory / ("texture.png" if mime_type == "image/png" else "texture.jpg")
    target = directory / "texture.ktx2"
    target.unlink(missing_ok=True)
    source.write_bytes(data)
    # Color maps prioritize download size. Normal and other data maps use
    # UASTC to retain channel accuracy, especially when viewed up close.
    encoding = (["--encode", "etc1s", "--qlevel", "160"] if color else
                ["--encode", "uastc", "--uastc_quality", "1", "--zcmp", "6"])
    subprocess.run(
        [encoder, "--t2", "--genmipmap", "--threads", "2",
         "--assign_oetf", "srgb" if color else "linear",
         "--assign_primaries", "bt709" if color else "none", *encoding, str(target), str(source)],
        check=True, capture_output=True, timeout=timeout,
    )
    compressed = target.read_bytes()
    if len(compressed) < 80 or not compressed.startswith(KTX2_MAGIC):
        raise ValueError("KTX encoder returned an invalid texture")
    width, height = struct.unpack_from("<II", compressed, 20)
    # KHR_texture_basisu requires both dimensions to be multiples of four.
    if not width or not height or width % 4 or height % 4:
        return None
    return compressed if len(compressed) < len(data) else None


def compress_glb_textures(output_path, encoder):
    """Replace eligible textures atomically, leaving the original on failure."""
    path = Path(output_path)
    original_size = path.stat().st_size
    with path.open("rb") as source:
        magic, version, total_size = struct.unpack("<4sII", source.read(12))
        json_size, json_kind = struct.unpack("<I4s", source.read(8))
        if (magic, version, total_size, json_kind) != (b"glTF", 2, original_size, b"JSON"):
            return
        model = json.loads(source.read(json_size))
        buffers = model.get("buffers", [])
        used = model.get("extensionsUsed", [])
        if (len(buffers) != 1 or "uri" in buffers[0] or BASIS_EXTENSION in used
                or any(extension.endswith("_meshopt_compression") for extension in used)):
            return
        bin_size, bin_kind = struct.unpack("<I4s", source.read(8))
        if bin_kind != b"BIN\0" or source.tell() + bin_size != total_size:
            return
        binary = memoryview(source.read(bin_size))

    textures = model.get("textures", [])
    images = model.get("images", [])
    views = model.get("bufferViews", [])
    users = defaultdict(list)
    for index, texture in enumerate(textures):
        if "source" in texture:
            users[texture["source"]].append(index)
    roles = defaultdict(set)
    for key, value in _fields(model.get("materials", [])):
        if key.endswith("Texture") and isinstance(value, dict) and "index" in value:
            roles[value["index"]].add(key in COLOR_SLOTS)

    image_views = Counter(image.get("bufferView") for image in images)
    other_views = {value for key, value in _fields({k: v for k, v in model.items() if k != "images"})
                   if key == "bufferView" and isinstance(value, int)}
    replacements = {}
    converted = 0
    deadline = time.monotonic() + 120
    with tempfile.TemporaryDirectory(prefix="archigen_ktx_", dir=path.parent) as directory:
        directory = Path(directory)
        for image_index, image in enumerate(images):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print("[OPTIMIZE] Texture encoding time budget reached; retaining remaining source textures")
                break
            view_index = image.get("bufferView")
            mime_type = image.get("mimeType")
            texture_indices = users[image_index]
            if (view_index is None or mime_type not in {"image/png", "image/jpeg"}
                    or image_views[view_index] != 1 or view_index in other_views or not texture_indices
                    or any(textures[index].get("extensions") or not roles[index] for index in texture_indices)):
                continue
            color_roles = set().union(*(roles[index] for index in texture_indices))
            if len(color_roles) != 1:
                continue
            view = views[view_index]
            start = view.get("byteOffset", 0)
            data = binary[start:start + view["byteLength"]]
            try:
                compressed = _encode_texture(encoder, directory, data, mime_type, color_roles.pop(), min(30, remaining))
            except subprocess.TimeoutExpired:
                print(f"[OPTIMIZE] Retaining source texture {image_index} after encoder timeout")
                continue
            except subprocess.CalledProcessError as exc:
                detail = (exc.stderr or b"").decode(errors="replace").strip().splitlines()
                print(f"[OPTIMIZE] Retaining source texture {image_index}: {detail[-1] if detail else exc.returncode}")
                continue
            if compressed is None:
                continue

            replacements[view_index] = compressed
            image["mimeType"] = "image/ktx2"
            for index in texture_indices:
                texture = textures[index]
                texture.setdefault("extensions", {})[BASIS_EXTENSION] = {"source": texture.pop("source")}
            converted += 1

        if not converted:
            return

        for field in ("extensionsUsed", "extensionsRequired"):
            model.setdefault(field, []).append(BASIS_EXTENSION)

        data_parts = []
        binary_size = 0
        for index, view in enumerate(views):
            start = view.get("byteOffset", 0)
            payload = replacements.get(index, binary[start:start + view["byteLength"]])
            view.update(byteOffset=binary_size, byteLength=len(payload))
            padding = b"\0" * (-len(payload) % 4)
            data_parts.extend((payload, padding))
            binary_size += len(payload) + len(padding)
        buffers[0]["byteLength"] = binary_size

        document = json.dumps(model, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        document += b" " * (-len(document) % 4)
        total_size = 28 + len(document) + binary_size
        if total_size >= original_size:
            return

        result = directory / "optimized.glb"
        with result.open("wb") as target:
            target.write(struct.pack("<4sIII4s", b"glTF", 2, total_size, len(document), b"JSON"))
            target.write(document)
            target.write(struct.pack("<I4s", binary_size, b"BIN\0"))
            target.writelines(data_parts)
        os.replace(result, path)
        print(f"[OPTIMIZE] KTX2: {converted} textures, {original_size / 1e6:.1f} MB -> {total_size / 1e6:.1f} MB")
