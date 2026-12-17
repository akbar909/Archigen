"""Discover, review, import and optionally publish residential Poly Haven assets."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from polyhaven_source import api, discover, download, prepare_gltf, validate_glb
from polyhaven_sync import ID, install, publish, verify

ROOT = Path(__file__).resolve().parents[1]


def review(items, path):
    cards = []
    for item in items:
        ident = item["id"]
        esc = html.escape
        url = item["thumbnail_url"]
        if not url.startswith("https://cdn.polyhaven.com/"):
            url = ""
        cards.append(f"""<article><label><input type="checkbox" value="{ident}">
          <img src="{esc(url)}" loading="lazy" alt=""><b>{esc(item['name'])}</b>
          <small>{item['category']} · {item['room']} · {item.get('polycount') or 'PBR'}</small>
          </label><a href="{item['source_url']}" target="_blank" rel="noopener">{ident} ↗</a></article>""")
    page = Path(__file__).with_name("polyhaven_review.html").read_text(encoding="utf-8")
    path.write_text(page.replace("<!--cards-->", "\n".join(cards)), encoding="utf-8")
    print(len(cards), "candidates", path.resolve())


def blender_path(value):
    candidates = [value, os.getenv("BLENDER_BIN"), shutil.which("blender"),
                  *sorted(Path("C:/Program Files/Blender Foundation").glob("Blender */blender.exe"), reverse=True)]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise ValueError("Pass --blender with the Blender executable path")


def build(item, folder, args):
    meta = dict(item)
    res = args.resolution or ("2k" if item["kind"] == "texture" else "1k")
    info = api("files/" + item["provider_id"])
    base = "assets/" + meta.pop("folder") + "/" + item["id"]
    if item["kind"] == "texture" and not args.resolution:
        channels = ("Diffuse", "nor_gl", "Rough")
        if sum(info[c].get(res, {}).get("jpg", {}).get("size", 100000000)
               for c in channels) > args.max_mb * 1000000:
            res = "1k"
    meta["texture_resolution"] = res
    if args.style:
        meta["style"] = args.style
    if item["kind"] == "model":
        prepare_gltf(folder, info["gltf"][res]["gltf"])
        subprocess.run([blender_path(args.blender), "--background", "--factory-startup",
                        "--disable-autoexec", "--python-exit-code", "1", "--python",
                        str(Path(__file__).with_name("polyhaven_convert.py")), "--",
                        str(folder), str(args.yaw), str(args.triangles)], check=True, timeout=240)
        data = (folder / "model.glb").read_bytes()
        meta.update(json.loads((folder / "dimensions.json").read_text()))
        meta.update(model_file=base + ".glb", format="glb", canonical_yaw_offset_deg=0,
                    imported_yaw_deg=args.yaw, triangles=validate_glb(data, args.triangles))
        if meta["category"] == "table_lamp":
            meta["mounting"] = {"surface": "tabletop"}
        elif meta["category"] == "ceiling_light":
            meta["mounting"] = {"surface": "ceiling"}
        files = {meta["model_file"]: data}
    else:
        from PIL import Image
        from io import BytesIO
        files = {}
        for channel, suffix in [("Diffuse", ""), ("nor_gl", "_normal"), ("Rough", "_roughness")]:
            data = download(info[channel][res]["jpg"])
            with Image.open(BytesIO(data)) as image:
                if image.format != "JPEG" or max(image.size) > int(res[0]) * 1024:
                    raise ValueError("Unexpected image format or dimensions")
                image.load()
            files[base + suffix + ".jpg"] = data
        meta.update(texture_file=base + ".jpg", format="jpg")
    if sum(map(len, files.values())) > args.max_mb * 1000000:
        raise ValueError("Final bundle exceeds --max-mb. Try --resolution 1k.")
    meta["files"] = {key: hashlib.sha256(data).hexdigest() for key, data in files.items()}
    return meta, files


def save(root, meta, files):
    record = root / "metadata" / (meta["id"] + ".json")
    primary = next(iter(files))
    digest = meta["files"][primary]
    for other in (root / "assets").rglob("*" + Path(primary).suffix):
        if other != root / primary and other.stat().st_size == len(files[primary]):
            if hashlib.sha256(other.read_bytes()).hexdigest() == digest:
                raise ValueError(f"Duplicate content: {other}")
    for key, data in files.items():
        if not (root / key).resolve().is_relative_to(root.resolve()):
            raise ValueError("Unsafe local destination")
        install(root / key, data)
    install(record, (json.dumps(meta, indent=2, sort_keys=True) + "\n").encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover", action="store_true")
    mode.add_argument("--ids", nargs="+", help="Exact approved ph_ IDs")
    mode.add_argument("--approved", type=Path, help="Selection JSON from review page")
    mode.add_argument("--publish", nargs="+", help="Publish existing local IDs without downloading")
    parser.add_argument("--textures", action="store_true", help="Discover architectural materials")
    parser.add_argument("--all", action="store_true", help="Discover models and materials together")
    parser.add_argument("--category")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--review", type=Path, default=Path("polyhaven-review.html"))
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--resolution", choices=["1k", "2k"])
    parser.add_argument("--style", nargs="+")
    parser.add_argument("--version", type=int, help="Import a revision under a new ID, e.g. --version 2")
    parser.add_argument("--yaw", type=int, choices=[0, 90, 180, 270], default=0)
    parser.add_argument("--max-mb", type=float, default=5)
    parser.add_argument("--triangles", type=int, default=50000)
    parser.add_argument("--blender")
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--bucket")
    parser.add_argument("--dry-run", action="store_true", help="Plan cloud writes only. Local imports still run.")
    args = parser.parse_args()
    if args.dry_run and not (args.sync or args.publish):
        parser.error("--dry-run requires --sync or --publish")
    if args.discover and args.sync:
        parser.error("Discovery cannot publish assets")
    if not 0 < args.max_mb <= 32 or not 0 < args.triangles <= 500000:
        parser.error("Choose a positive budget up to 32 MB and 500000 triangles")
    root = args.root.resolve()
    if args.discover:
        sources = (False, True) if args.all else (args.textures,)
        items = [i for textures in sources for i in discover(textures)
                 if (not args.category or args.category == i["category"])
                 and not (root / "metadata" / (i["id"] + ".json")).exists()]
        review(items[:args.limit], args.review)
        return
    ids = args.ids or args.publish or json.loads(args.approved.read_text(encoding="utf-8"))
    if not isinstance(ids, list) or not ids or not all(isinstance(v, str) and ID.fullmatch(v) for v in ids):
        parser.error("Select at least one valid ph_ ID")
    if args.version is not None and (args.version < 2 or args.publish):
        parser.error("--version must be at least 2 and only applies to imports")
    suffix = f"_v{args.version}" if args.version else ""
    ids = list(dict.fromkeys(ident + suffix for ident in ids))
    if not args.publish:
        missing = []
        for ident in ids:
            record = root / "metadata" / (ident + ".json")
            if record.is_file():
                meta = json.loads(record.read_text(encoding="utf-8"))
                if meta["id"] != ident:
                    raise ValueError(f"Metadata identity mismatch: {ident}")
                verify(root, meta)
                print("Already imported", ident)
            else:
                missing.append(ident)
        candidates = {}
        for textures in (False, True):
            if set(missing) <= candidates.keys():
                break
            for item in discover(textures):
                item["id"] += suffix
                if item["id"] in missing:
                    candidates[item["id"]] = item
        if set(missing) - candidates.keys():
            parser.error(f"Unknown or filtered IDs: {sorted(set(missing) - candidates.keys())}")
        failures = []
        for ident in missing:
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    meta, files = build(candidates[ident], Path(tmp), args)
                    save(root, meta, files)
                    print("Imported", ident, meta["files"])
            except Exception as exc:
                print(f"Skipped {ident}: {exc}", file=sys.stderr)
                failures.append(ident)
        if failures:
            raise ValueError(f"Failed IDs: {failures}. Successful imports retained locally. No cloud writes.")
    if args.sync or args.publish:
        from dotenv import load_dotenv
        from sync_s3_assets import get_s3_client
        load_dotenv(ROOT.parent / "backend" / "api.env")
        bucket = args.bucket or os.getenv("AWS_S3_BUCKET")
        if not bucket:
            parser.error("Set --bucket or AWS_S3_BUCKET")
        print("Target bucket:", bucket)
        publish(root, ids, get_s3_client(), bucket, args.dry_run)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        sys.exit(f"Import stopped: {type(error).__name__}: {error}")
