"""Offline reference import. Run with a JSON manifest of independently sourced cases."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import median
from xml.etree import ElementTree

from utils.design_quality import signature


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def rplan(path, labels):
    """Use instance masks and category map from the supplied release. No metric inference."""
    from PIL import Image
    with Image.open(path) as image:
        if image.mode != "RGBA" or max(image.size) > 2048:
            raise ValueError("Expected a four-channel RPLAN mask.")
        pixels = image.load()
        boxes = {}
        labels_by_instance = defaultdict(Counter)
        neighbors = Counter()
        for y in range(image.height):
            for x in range(image.width):
                _, label, instance, _ = pixels[x, y]
                if not instance or str(label) not in labels:
                    continue
                labels_by_instance[instance][labels[str(label)]] += 1
                box = boxes.setdefault(instance, [x,y,x,y])
                box[:] = [min(box[0],x), min(box[1],y), max(box[2],x), max(box[3],y)]
                for dx, dy in ((1,0),(0,1)):
                    for step in range(1, 6):
                        u, v = x+dx*step, y+dy*step
                        if u >= image.width or v >= image.height:
                            break
                        other = pixels[u,v][2]
                        if other:
                            if other != instance:
                                neighbors[tuple(sorted((instance, other)))] += 1
                            break
    rooms = [dict(id=i, type=labels_by_instance[i].most_common(1)[0][0],
                  dimensions=dict(width=c-a+1, depth=d-b+1)) for i,(a,b,c,d) in boxes.items()]
    if len(rooms) < 2:
        raise ValueError("Insufficient labeled instances in RPLAN mask.")
    return signature(dict(rooms=rooms, walls=[dict(connected_rooms=pair) for pair,n in neighbors.items() if n >= 4]))


def model_categories(records):
    result = {}
    for row in records:
        key, category = row["model_id"], row["category"]
        if not isinstance(key, str) or not key.strip() or key in result:
            raise ValueError(f"Invalid or duplicate model_id: {key}")
        if category is not None and (not isinstance(category, str) or not category.strip()):
            raise ValueError(f"Invalid category for {key}")
        result[key] = category.strip() if category else ""
    return result


def valid_position(pos):
    # Corrupt scene transforms can be finite but exceed 1e30 metres.
    # A generous 1 km envelope keeps those out of residential statistics.
    return (isinstance(pos, list) and len(pos) == 3 and
            all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= 1000 for x in pos))


def front_lookup(scene):
    refs = defaultdict(set)
    for item in scene["furniture"]:
        if item.get("valid", True):
            refs[item["uid"]].add(item["jid"])
    return ({uid: next(iter(ids)) for uid, ids in refs.items() if len(ids) == 1},
            {uid for uid, ids in refs.items() if len(ids) > 1})


def front_pairs(scene, models):
    """Nearest same-room anchor per target, horizontal centre distances in metres."""
    by_uid = {uid: models.get(key, "").lower() for uid, key in front_lookup(scene)[0].items()}
    for room in scene["scene"]["room"]:
        groups = defaultdict(list)
        for obj in room["children"]:
            category = by_uid.get(obj["ref"], "")
            if not category or not valid_position(obj.get("pos")):
                continue
            if "sofa" in category.split() and "table" not in category:
                category = "sofa"
            elif category in {"king-size bed", "double bed", "single bed", "kids bed", "bunk bed", "bed frame"}:
                category = "bed"
            groups[category].append(obj["pos"])
        for anchor, target in (("sofa", "coffee table"), ("bed", "nightstand"),
                               ("dining table", "dining chair")):
            if groups[anchor]:
                for obj in groups[target]:
                    distance = min(math.hypot(obj[0]-p[0], obj[2]-p[2]) for p in groups[anchor])
                    yield anchor, room.get("type", "Unknown"), distance


def front_distances(scene, models):
    for anchor, _, distance in front_pairs(scene, models):
        if anchor == "sofa" and .75 <= distance <= 2.5:
            yield round(distance, 3)


def build(manifest, pairs=None):
    rows, sources, distances = [], [], []
    catalogs = {}
    families, fingerprints, ids = {}, {}, set()
    for record in read(manifest):
        source, key, family, license_id, split = (record[k] for k in ("source","id","family","license","split"))
        if not all((key, family, license_id)) or key in ids or split not in ("train","validation","test"):
            raise ValueError(f"Invalid provenance or split for {key}")
        ids.add(key)
        path = manifest.parent / record["path"]
        digest = sha256(path.read_bytes()).hexdigest()
        if families.setdefault(family, split) != split or fingerprints.setdefault(digest, split) != split:
            raise ValueError(f"Related samples cross splits at {key}")
        meta = dict(id=key, family=family, license=license_id, source=source, split=split, sha256=digest)
        sources.append(meta)
        if source == "archigen":
            from utils.architectural_preflight import validate_and_repair_design
            doc, report = validate_and_repair_design(read(path))
            if report["critical_errors"]:
                raise ValueError(f"{key} failed preflight: {report['critical_errors'][0]}")
            plans = [signature(f) for f in doc["floors"]]
            if pairs is not None and record.get("review") == "approved":
                prompt = str(record.get("prompt") or "").strip()
                if not prompt or not record.get("reviewer"):
                    raise ValueError(f"{key} needs the approved prompt and reviewer")
                from utils.architectural_schema_v3 import validate_schema_v3
                valid, errors = validate_schema_v3(doc)
                if not valid or report["repairs"]:
                    raise ValueError(f"{key} requires review after normalization: {errors or report['repairs']}")
                artifacts = {}
                for kind, file in record.get("artifacts", {}).items():
                    artifact = manifest.parent / file
                    artifacts[kind] = dict(path=str(artifact.resolve()),
                                           sha256=sha256(artifact.read_bytes()).hexdigest())
                pairs.append(dict(provenance=meta, prompt=prompt, design=doc, artifacts=artifacts,
                                  reviewer=record["reviewer"], corrections=record.get("corrections", [])))
        elif source == "rplan":
            plans = [rplan(path, record["labels"])]
        elif source == "3d-front":
            model_path = (manifest.parent / record["models"]).resolve()
            if model_path not in catalogs:
                catalogs[model_path] = model_categories(read(model_path))
            models = catalogs[model_path]
            values = list(front_distances(read(path), models))
            meta["pairs"] = len(values)
            if split == "train":
                distances.extend(values)
            continue
        elif source == "cubicasa":
            classes = [node.get("class", "").split() for node in ElementTree.parse(path).iter()]
            meta["annotations"] = {kind: sum(kind in tokens for tokens in classes)
                                   for kind in ("Space","Wall","Door","Window")}
            continue
        elif source == "structured3d":
            data = read(path)
            meta["annotations"] = {k: len(data[k]) for k in ("planes","lines","junctions","semantics")}
            if len(data["planeLineMatrix"]) != len(data["planes"]) or len(data["lineJunctionMatrix"]) != len(data["lines"]):
                raise ValueError(f"{key} inconsistent incidence matrices")
            continue
        else:
            raise ValueError(f"Unsupported source {source}")
        rows.extend(dict(id=f"{key}/{i}", split=split, **plan) for i,plan in enumerate(plans))
    output = dict(version=1, plans=rows, sources=sources)
    if distances:
        output["sofa_table_distance"] = median(distances)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--pairs", type=Path, help="Export explicitly reviewed ArchiGen prompt/design pairs")
    args = parser.parse_args()
    pairs = []
    result = build(args.manifest, pairs if args.pairs else None)
    if args.pairs:
        args.pairs.write_text("".join(json.dumps(pair)+"\n" for pair in pairs), encoding="utf-8")
        print(f"Exported {len(pairs)} approved pairs.")
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Imported {len(result['sources'])} sources and {len(result['plans'])} floor signatures.")
