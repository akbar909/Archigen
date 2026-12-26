"""Extract furniture-only scene data into an ignored, reusable local cache."""
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "datasets"
RAW = ROOT / "raw" / "3D-FRONT"
CACHE = ROOT.parent / ".agent-cache" / "front-scenes"


def extract(path):
    out = CACHE / path.relative_to(RAW)
    digest = sha256()
    data = path.read_bytes()
    digest.update(data)
    fingerprint = digest.hexdigest()
    if out.exists() and json.loads(out.read_bytes())["sha256"] == fingerprint:
        return
    scene = json.loads(data)
    furniture = [{k: item.get(k) for k in ("uid", "jid", "sourceCategoryId", "title")} |
                 {"valid": item.get("valid", True)} for item in scene["furniture"]]
    uids = {f["uid"] for f in furniture}
    meshes = {m["uid"] for m in scene.get("mesh", [])}
    rooms = []
    unresolved = 0
    for room in scene["scene"]["room"]:
        children = []
        for child in room["children"]:
            if child["ref"] in uids:
                children.append({"ref": child["ref"], "pos": child.get("pos"), "rot": child.get("rot")})
            elif child["ref"] not in meshes:
                unresolved += 1
        rooms.append({"type": room.get("type") or "Unknown", "children": children})
    out.parent.mkdir(parents=True, exist_ok=True)
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(dict(sha256=fingerprint, furniture=furniture,
                                    scene=dict(room=rooms), unresolved=unresolved)), encoding="utf8")
    temp.replace(out)


def inventory():
    paths = sorted(RAW.rglob("*.json"))
    if not paths:
        raise ValueError(f"No scenes under {RAW}")
    with ProcessPoolExecutor(max_workers=4) as pool:
        for n, _ in enumerate(pool.map(extract, paths), 1):
            if n % 500 == 0 or n == len(paths):
                print(f"Checked {n}/{len(paths)} scenes", flush=True)
    return [CACHE / p.relative_to(RAW) for p in paths]


if __name__ == "__main__":
    inventory()
