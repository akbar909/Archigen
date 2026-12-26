"""Encode embedded GLB textures while keeping mesh data and scene metadata intact."""

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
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
DEFAULT_MAX_TEXTURE_DIMENSION = 1024


def _fields(value):
    """Yield fields from a glTF object and its nested structures."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield key, child
            yield from _fields(child)
    elif isinstance(value, list):
        for child in value:
            yield from _fields(child)


def _image_dimensions(data, mime_type):
    if mime_type == "image/png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return struct.unpack_from(">II", data, 16)
    if mime_type != "image/jpeg" or data[:2] != b"\xff\xd8":
        return None

    offset = 2
    while offset < len(data):
        if data[offset] != 0xFF:
            offset += 1
            continue
        while offset < len(data) and data[offset] == 0xFF:
            offset += 1
        if offset >= len(data):
            break
        marker = data[offset]
        offset += 1
        if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
            continue
        if offset + 2 > len(data):
            break
        segment_length = struct.unpack_from(">H", data, offset)[0]
        if segment_length < 2 or offset + segment_length > len(data):
            break
        if marker in {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}:
            height, width = struct.unpack_from(">HH", data, offset + 3)
            return width, height
        offset += segment_length
    return None


def _encode_texture(encoder, directory, data, mime_type, color, timeout,
                    max_dimension=DEFAULT_MAX_TEXTURE_DIMENSION):
    source = directory / ("texture.png" if mime_type == "image/png" else "texture.jpg")
    target = directory / "texture.ktx2"
    target.unlink(missing_ok=True)
    source.write_bytes(data)
    dimensions = _image_dimensions(data, mime_type)
    scale = min(1.0, max_dimension / max(dimensions)) if dimensions and min(dimensions) > 0 else 1.0
    resize_args = ["--scale", f"{scale:.8g}"] if scale < 1 else []
    # Color maps prioritize download size. Normal and other data maps use
    # UASTC to retain channel accuracy, especially when viewed up close.
    encoding = (["--encode", "etc1s", "--qlevel", "160"] if color else
                ["--encode", "uastc", "--uastc_quality", "1", "--zcmp", "6"])
    subprocess.run(
        [encoder, "--t2", "--genmipmap", "--threads", "2", *resize_args,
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


def compress_glb_textures(output_path, encoder, max_dimension=DEFAULT_MAX_TEXTURE_DIMENSION):
    """Replace eligible textures atomically, leaving the original on failure."""
    path = Path(output_path)
    original_size = path.stat().st_size
    with path.open("rb") as source:
        magic, version, total_size = struct.unpack("<4sII", source.read(12))
        json_size, json_kind = struct.unpack("<I4s", source.read(8))
        if (magic, version, total_size, json_kind) != (b"glTF", 2, original_size, b"JSON"):
            return False
        model = json.loads(source.read(json_size))
        buffers = model.get("buffers", [])
        used = model.get("extensionsUsed", [])
        if (len(buffers) != 1 or "uri" in buffers[0] or BASIS_EXTENSION in used
                or any(extension.endswith("_meshopt_compression") for extension in used)):
            return False
        bin_size, bin_kind = struct.unpack("<I4s", source.read(8))
        if bin_kind != b"BIN\0" or source.tell() + bin_size != total_size:
            return False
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
                compressed = _encode_texture(
                    encoder, directory, data, mime_type, color_roles.pop(), min(30, remaining),
                    max_dimension=max_dimension,
                )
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
            return False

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
            return False

        result = directory / "optimized.glb"
        with result.open("wb") as target:
            target.write(struct.pack("<4sIII4s", b"glTF", 2, total_size, len(document), b"JSON"))
            target.write(document)
            target.write(struct.pack("<I4s", binary_size, b"BIN\0"))
            target.writelines(data_parts)
        os.replace(result, path)
        print(f"[OPTIMIZE] KTX2: {converted} textures, {original_size / 1e6:.1f} MB -> {total_size / 1e6:.1f} MB")
        return True


def _glb_paths(paths, recursive):
    seen = set()
    for candidate in paths:
        path = Path(candidate)
        if path.is_file() and path.suffix.lower() == ".glb":
            candidates = [path]
        elif path.is_dir():
            candidates = path.rglob("*.glb") if recursive else path.glob("*.glb")
        else:
            raise FileNotFoundError(f"GLB path does not exist: {path}")
        for item in candidates:
            resolved = item.resolve()
            if resolved not in seen:
                seen.add(resolved)
                yield item


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compress embedded textures in GLB files with KTX2.")
    parser.add_argument("paths", nargs="+", type=Path, help="GLB file or directory")
    parser.add_argument("--recursive", action="store_true", help="Search directories recursively")
    parser.add_argument("--encoder", default=shutil.which("toktx"), help="Path to toktx executable")
    parser.add_argument(
        "--max-dimension", type=int, default=DEFAULT_MAX_TEXTURE_DIMENSION,
        help=f"Downscale larger source textures to this maximum edge (default: {DEFAULT_MAX_TEXTURE_DIMENSION})",
    )
    args = parser.parse_args(argv)
    if not args.encoder:
        parser.error("toktx was not found; install KTX-Software or pass --encoder")
    if args.max_dimension < 1:
        parser.error("--max-dimension must be positive")

    changed = 0
    before_bytes = 0
    after_bytes = 0
    failures = []
    try:
        files = list(_glb_paths(args.paths, args.recursive))
    except (OSError, FileNotFoundError) as error:
        print(f"[ERROR] {error}", file=sys.stderr)
        return 1
    if not files:
        print("[ERROR] No GLB files found", file=sys.stderr)
        return 1

    for path in files:
        before = path.stat().st_size
        try:
            optimized = compress_glb_textures(path, args.encoder, args.max_dimension)
        except (OSError, ValueError, struct.error, json.JSONDecodeError) as error:
            failures.append(path)
            print(f"[ERROR] {path}: {error}", file=sys.stderr)
            continue
        after = path.stat().st_size
        if optimized:
            changed += 1
            before_bytes += before
            after_bytes += after
        else:
            print(f"[OPTIMIZE] Unchanged: {path}")

    if changed:
        saved = before_bytes - after_bytes
        print(f"[OPTIMIZE] Updated {changed}/{len(files)} GLBs; saved {saved / 1e6:.1f} MB")
    else:
        print(f"[OPTIMIZE] No GLBs were reduced ({len(files)} checked)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
