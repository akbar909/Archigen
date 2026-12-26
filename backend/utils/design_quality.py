"""Compare feasible designs without relaxing hard geometric constraints."""
from collections import Counter, defaultdict
from functools import lru_cache
import json
import math
import os
from pathlib import Path

from utils.architectural_schema_v3 import MIN_ROOM_DIMENSIONS


@lru_cache(maxsize=2)
def _load_index(path, modified):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("version") != 1:
        raise ValueError("Unsupported design reference index.")
    return data


def reference_index():
    path = os.getenv("ARCHIGEN_REFERENCE_INDEX")
    if not path:
        return {}
    return _load_index(path, Path(path).stat().st_mtime_ns)


def lounge_spacing():
    return min(1.55, max(1.15, reference_index().get("sofa_table_distance", 1.25)))


def signature(floor):
    rooms = {r["id"]: r["type"] for r in floor["rooms"]}
    proportions = defaultdict(list)
    for room in floor["rooms"]:
        dims = room["dimensions"]
        w, d = dims["width"], dims["depth"]
        if min(w, d) > 0:
            proportions[room["type"]].append(round(max(w,d)/min(w,d), 2))
    links = set()
    for wall in floor.get("walls", []):
        pair = sorted(rooms[i] for i in wall.get("connected_rooms", []) if i in rooms)
        if len(pair) == 2:
            links.add("/".join(pair))
    return dict(ratios={k: sorted(v) for k,v in proportions.items()}, links=sorted(links))


def reference_distance(sample, rows):
    best = None
    for ref in rows:
        if ref["split"] != "train":
            continue
        common = sample["ratios"].keys() & ref["ratios"].keys()
        if len(common) < 2:
            continue
        pairs = [(a,b) for k in common for a,b in zip(sample["ratios"][k], ref["ratios"][k])]
        total = sum(max(len(sample["ratios"].get(k, [])), len(ref["ratios"].get(k, [])))
                    for k in sample["ratios"].keys() | ref["ratios"].keys())
        links = set(sample["links"]) | set(ref["links"])
        distance = 1-len(pairs)/total + sum(abs(math.log(a/b)) for a,b in pairs)/len(pairs)
        if links:
            distance += .4 * len(set(sample["links"]) ^ set(ref["links"]))/len(links)
        best = min(best or (math.inf, ""), (round(distance, 4), ref["id"]))
    return best


def assess(doc):
    architecture = doc["architecture"]
    road = doc["site"]["road"]["side"]
    metrics = Counter()
    references = []
    rows = reference_index().get("plans", [])
    for f in doc["floors"]:
        by_id = {r["id"]: r["type"] for r in f["rooms"]}
        glazed = {w.get("room_id") or w.get("roomId") for w in f["windows"]}
        for r in f["rooms"]:
            kind, dims = r["type"], r["dimensions"]
            if kind in {"bedroom", "master_bedroom", "living_room", "drawing_room", "home_office", "kitchen"}:
                metrics["unlit_rooms"] += int(r["id"] not in glazed)
                w, d = sorted((dims["width"], dims["depth"]))
                a, b = sorted(MIN_ROOM_DIMENSIONS[kind])
                metrics["size_penalty"] += round(max(0, a-w)+max(0, b-d)+max(0, d/w-1.85), 2)
        for door in f["doors"]:
            if door["type"] == "garage_door" and door.get("wall_side") != road:
                metrics["off_road_garages"] += 1
            connected = {by_id.get(i) for i in door.get("connected_room_ids", [])}
            if connected & {"bedroom","master_bedroom","bathroom"} and connected & {"kitchen","drawing_room","garage"}:
                metrics["privacy_conflicts"] += 1
        if rows and (match := reference_distance(signature(f), rows)):
            references.append(match[1])
            metrics["reference_distance"] += match[0]
    metrics["missed_connections"] = len(architecture.get("adjacency_preferences", []))-architecture.get("adjacency_matched", 0)
    metrics["wet_misalignment"] = 1-architecture.get("wet_core_alignment", 1)
    penalty = (10*metrics["missed_connections"] + 12*metrics["off_road_garages"] +
               3*metrics["privacy_conflicts"] + 2*metrics["unlit_rooms"] + metrics["size_penalty"] +
               2*metrics["wet_misalignment"] + .5*metrics["reference_distance"])
    return dict(penalty=round(penalty, 3), metrics=dict(metrics), references=references)
