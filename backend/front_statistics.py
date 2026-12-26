"""Offline descriptive statistics. No runtime index or train/test assignment."""
from collections import Counter, defaultdict
import json
from hashlib import sha256
from statistics import mean, median, quantiles
from uuid import UUID

from front_inventory import ROOT, CACHE, inventory
from reference_import import front_lookup, front_pairs, front_distances, model_categories, read, valid_position

MODEL_FILE = ROOT / "raw" / "3d-future" / "model_info.json"
OUTPUT = ROOT / "processed" / "3d-front"


def validate_models(rows):
    categories = model_categories(rows)
    for row in rows:
        key = row["model_id"]
        if str(UUID(key)) != key.lower():
            raise ValueError(f"Malformed model ID {key}")
        for field in ("super-category", "style", "theme", "material"):
            value = row[field]
            if field in ("theme", "material") and value is None:
                continue
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"Invalid {field} for {key}")
    return categories


def distribution(values):
    if not values:
        return {"count": 0}
    cuts = quantiles(values, n=10, method="inclusive") if len(values) > 1 else values * 9
    return dict(count=len(values), **{k: round(v, 4) for k, v in
                dict(min=min(values), p10=cuts[0], median=median(values), mean=mean(values),
                     p90=cuts[-1], max=max(values)).items()})


def analyze(paths, rows):
    models = validate_models(rows)
    supers = {r["model_id"]: r["super-category"] for r in rows}
    def status(key):
        if key not in models:
            return "absent"
        return "categorized" if models[key] else "no_category"

    def coverage(keys):
        counts = Counter(status(key) for key in keys)
        total = sum(counts.values())
        return dict(total=total, **counts,
                    matched_pct=round(100*(total-counts["absent"])/total, 3) if total else None,
                    categorized_pct=round(100*counts["categorized"]/total, 3) if total else None)

    all_ids, valid_ids, placed = Counter(), Counter(), Counter()
    totals, rooms, examples = Counter(), Counter(), {}
    placements, pairs, room_pairs = defaultdict(Counter), defaultdict(list), defaultdict(list)
    accepted, scene_stats = [], []
    missing_titles = Counter()
    for path in paths:
        doc = read(path)
        name = path.relative_to(CACHE).as_posix()
        totals["unresolved_child_refs"] += doc["unresolved"]
        by_uid, conflicts = front_lookup(doc)
        totals["conflicting_uids"] += len(conflicts)
        seen = set()
        titles = {}
        for item in doc["furniture"]:
            key = item["jid"]
            all_ids[key] += 1
            if status(key) != "categorized":
                examples.setdefault(key, dict(scene=name, source_category=item["sourceCategoryId"],
                                              title=item["title"], super_category=supers.get(key)))
            if item["valid"]:
                titles[item["uid"]] = (item["title"] or "").strip().lower() or "[untitled]"
                valid_ids[key] += 1
                pair = (item["uid"], key)
                totals["duplicate_declarations"] += int(pair in seen)
                seen.add(pair)
        scene_ids = []
        for room in doc["scene"]["room"]:
            kind = room["type"]
            rooms[kind] += 1
            for child in room["children"]:
                if child["ref"] in conflicts:
                    totals["ambiguous_refs"] += 1
                    continue
                if child["ref"] not in by_uid:
                    totals["invalid_furniture_refs"] += 1
                    continue
                if not valid_position(child["pos"]):
                    totals["invalid_positions"] += 1
                    continue
                key = by_uid[child["ref"]]
                scene_ids.append(key)
                placed[key] += 1
                if key not in models:
                    missing_titles[titles[child["ref"]]] += 1
                placements[kind][models.get(key) or f"[{status(key)}]"] += 1
        for anchor, room, distance in front_pairs(doc, models):
            pairs[anchor].append(distance)
            room_pairs[anchor, room].append(distance)
        distances = list(front_distances(doc, models))
        accepted.extend(distances)
        scene_stats.append(dict(scene=name, sha256=doc["sha256"], placements=coverage(scene_ids),
                                accepted_sofa_pairs=len(distances)))

    report = dict(scenes=len(paths), rooms=sum(rooms.values()), **totals,
                  metadata=dict(records=len(rows), nulls={k: sum(r[k] is None for r in rows) for k in rows[0]},
                                uncategorized_groups=Counter(supers[k] for k in models if not models[k])),
                  all_ids=coverage(all_ids), valid_ids=coverage(valid_ids), placed_ids=coverage(placed),
                  all_records=coverage(all_ids.elements()), valid_records=coverage(valid_ids.elements()),
                  placements=coverage(placed.elements()), unused_models=len(models.keys()-all_ids.keys()),
                  scenes_missing_ids=sum(bool(s["placements"].get("absent")) for s in scene_stats),
                  scenes_without_categories=sum(bool(s["placements"].get("no_category")) for s in scene_stats),
                  raw_nearest_m={k: distribution(v) for k,v in pairs.items()},
                  accepted_sofa_m=distribution(accepted), rejected_sofa_pairs=len(pairs["sofa"])-len(accepted))
    issues = [dict(model_id=k, reason=status(k), records=all_ids[k], valid_records=valid_ids[k],
                   placements=placed[k], **examples[k]) for k in sorted(examples, key=lambda k: -placed[k])]
    return {"summary": report, "unmatched": issues, "scenes": scene_stats,
            "missing_titles": dict(missing_titles.most_common()),
            "placements": {k: dict(rooms=n, categories=placements[k]) for k,n in rooms.items()},
            "spacing": [dict(anchor=k, room=r, **distribution(v)) for (k,r),v in sorted(room_pairs.items())]}


def main(paths=None):
    rows = read(MODEL_FILE)
    if len(rows) != 16563:
        raise ValueError("Unexpected release size")
    results = analyze(inventory() if paths is None else paths, rows)
    results["summary"]["metadata"]["sha256"] = sha256(MODEL_FILE.read_bytes()).hexdigest()
    OUTPUT.mkdir(exist_ok=True, parents=True)
    for name, data in results.items():
        temp = OUTPUT / (name + ".tmp")
        temp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8")
        temp.replace(OUTPUT / (name + ".json"))
    print(json.dumps(results["summary"]))


if __name__ == "__main__":
    main()
