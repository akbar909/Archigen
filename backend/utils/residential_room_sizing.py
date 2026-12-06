"""Reduce oversized generated rooms while keeping shared access and support."""

from utils.architectural_concepts import enclosed_voids, rectangle_cover, room_rect
from utils.architectural_schema_v3 import MIN_ROOM_DIMENSIONS
from utils.stair_geometry import stair_approach_box, stair_side_passage_boxes


# Finished room proportions for ordinary residential programs, in metres.
# These are sizing targets rather than code minima.
TARGET_SPANS = {
    "bathroom": (2.35, 2.75), "master_bathroom": (2.65, 3.05),
    "powder_room": (1.55, 1.90), "bedroom": (4.35, 4.75),
    "master_bedroom": (4.65, 5.20), "guest_room": (3.85, 4.35),
    "kitchen": (4.25, 4.75), "dining_room": (4.45, 4.85),
    "living_room": (5.40, 5.80), "drawing_room": (4.95, 5.4),
    "home_office": (3.50, 4.10), "stair_lobby": (3.35, 5.45),
    "laundry": (2.45, 2.9), "storage_room": (2.45, 2.9),
}


def shared_bathrooms(rooms):
    return [room for room in rooms if room["type"] == "bathroom" and not room.get("ensuite_for_room_id")]


def upper_bathroom_layout_error(design, *, requested=()):
    """Check generated floors with multiple shared bathrooms before accepting a plan."""
    custom_sizes = {tuple(sorted((round(w, 2), round(d, 2)))) for kind, w, d in requested if kind == "bathroom"}
    for floor in design["floors"][1:]:
        bathrooms = shared_bathrooms(floor["rooms"])
        if len(bathrooms) < 2:
            continue
        common_rooms = {room["id"] for room in floor["rooms"] if room["type"] in {
            "hallway", "corridor", "stair_lobby", "living_room", "foyer",
        }}
        for bath in bathrooms:
            if not any(bath["id"] in (connected := set(door.get("connected_room_ids", [])))
                       and connected & common_rooms for door in floor["doors"]):
                return f"{bath['name']} needs a door from the upstairs hall or another shared space."
            dims = bath["dimensions"]
            spans = tuple(sorted((dims["width"], dims["depth"])))
            if spans[1] > 3.5 and spans not in custom_sizes:
                return f"{bath['name']} could not be fitted within the automatic bathroom sizing limit."
    return None


def _overlap(a, b):
    return min(a[2], b[2])-max(a[0], b[0]), min(a[3], b[3])-max(a[1], b[1])


def _share_door_edge(a, b):
    x, y = _overlap(a, b)
    return abs(x) <= .015 and y >= 1.15 or abs(y) <= .015 and x >= 1.15


def _area(rectangles):
    return sum((right-left)*(top-bottom) for left, bottom, right, top in rectangles)


def _connected(boxes):
    if not boxes:
        return True
    seen, pending = {0}, [0]
    while pending:
        i = pending.pop()
        for j, box in enumerate(boxes):
            if j not in seen and _share_door_edge(boxes[i], box):
                pending.append(j)
                seen.add(j)
    return len(seen) == len(boxes)


def _trim_candidates(box, width, depth):
    x0, y0, x1, y1 = box
    for w, d in ((width, depth), (x1-x0, depth), (width, y1-y0)):
        for x in (x0, x1-w):
            for y in (y0, y1-d):
                yield tuple(round(value, 2) for value in (x, y, x+w, y+d))


def _close_sizing_gaps(rooms, boxes, original, lower, original_voids):
    """Restore shared edges lost during sizing without filling open courts."""
    movable = {"bedroom", "master_bedroom", "guest_room"}
    for axis in (0, 1):
        cross = 1-axis
        for index in sorted(range(len(rooms)), key=lambda i: original[i][axis]):
            room = rooms[index]
            if room["type"] not in movable or room.get("locked") or room.get("ensuite_id"):
                continue
            box = boxes[index]
            for neighbor, other in enumerate(boxes):
                # Only close a gap at a former shared wall. Existing voids,
                # terraces and recesses retain their original footprint.
                if abs(original[index][axis]-original[neighbor][axis+2]) > .015:
                    continue
                gap = box[axis]-other[axis+2]
                if not .015 < gap < 2.4 or _overlap(box, other)[cross] < 1.15:
                    continue
                shifted = list(box)
                shifted[axis] = other[axis+2]
                shifted[axis+2] = round(box[axis+2]-gap, 2)
                shifted = tuple(shifted)
                if (_area(rectangle_cover([shifted], original)) > .012
                        or _area(rectangle_cover([shifted], lower)) > _area(rectangle_cover([box], lower))+.012
                        or any(min(_overlap(shifted, r)) > .01 for i, r in enumerate(boxes) if i != index)):
                    continue
                updated = boxes[:index]+[shifted]+boxes[index+1:]
                if _connected(updated) and not rectangle_cover(enclosed_voids(updated), original_voids):
                    boxes[index] = shifted
                    room["position"].update(x=shifted[0], y=shifted[1])
                    break


def add_upper_gallery(engine, rooms, stair, level):
    """Give rooms along a shared upper frontage access from the stair landing."""
    host = next((r for r in rooms if r["id"] == stair["room_ids_by_level"].get(str(level))), None)
    if not host or any(r["type"] in {"hallway", "corridor"} for r in rooms):
        return
    x0, y0, x1, _ = room_rect(host)
    frontage = sorted((r for r in rooms if r is not host and abs(room_rect(r)[1]-y0) < .02),
                      key=lambda r: r["position"]["x"])
    if len(frontage) < 2 or abs(room_rect(frontage[0])[0]-x1) > .02:
        return
    if any(abs(room_rect(a)[2]-room_rect(b)[0]) > .02 for a,b in zip(frontage, frontage[1:])):
        return
    depth = 1.45
    if any(r.get("locked") or r["dimensions"]["depth"] < MIN_ROOM_DIMENSIONS.get(r["type"], (1.5,1.8))[1]+depth
           for r in frontage):
        return
    for room in frontage:
        room["position"]["y"] = round(y0+depth, 2)
        room["length"] = room["dimensions"]["depth"] = round(room["dimensions"]["depth"]-depth, 2)
    gallery = engine._create_room_dict(
        room_id=f"upper_landing_gallery_l{level}", name="Upper Landing Hall", room_type="hallway",
        x=x1, y=y0, z=host["position"]["z"], w=round(room_rect(frontage[-1])[2]-x1, 2), d=depth,
        materials=engine._default_materials("hallway"), floor_idx=level,
    )
    gallery["generated_circulation"] = True
    rooms.append(gallery)


def size_rooms(rooms_by_level, stair, orientation, conservative=False, requested=(), room_types=None,
               preserve_stair_side_passage=False):
    """Trim outer room edges and leave unused land outside the footprint."""
    boxes_by_level = [[room_rect(room) for room in rooms] for rooms in rooms_by_level]
    explicit = {}
    for kind, w, d in requested:
        matching = next((r for rooms in rooms_by_level for r in rooms if r["type"] == kind and r["id"] not in explicit), None)
        if matching is None:
            raise ValueError(f"The requested {kind.replace('_', ' ')} dimensions have no matching room.")
        min_w, min_d = MIN_ROOM_DIMENSIONS.get(kind, (1.5, 1.8))
        if not (w >= min_w and d >= min_d or d >= min_w and w >= min_d):
            raise ValueError(f"The requested {kind.replace('_', ' ')} dimensions leave insufficient room clearance.")
        explicit[matching["id"]] = w, d
    for level in reversed(range(len(rooms_by_level))):
        rooms = rooms_by_level[level]
        boxes = boxes_by_level[level]
        original = boxes.copy()
        original_voids = enclosed_voids(original)
        bathrooms_with_shared_access = shared_bathrooms(rooms) if level else []
        halls = [i for i, room in enumerate(rooms) if room["type"] in {"hallway", "corridor", "stair_lobby"}]
        above = boxes_by_level[level+1] if level+1 < len(boxes_by_level) else []
        unsupported = _area(rectangle_cover(above, boxes))
        for index, room in enumerate(rooms):
            if room_types is not None and room["type"] not in room_types:
                continue
            spans = TARGET_SPANS.get(room["type"])
            specified = explicit.get(room["id"])
            if not spans or room.get("locked"):
                continue
            box = boxes[index]
            width, depth = box[2]-box[0], box[3]-box[1]
            scale = {"small": .9, "large": 1.15}.get(room.get("preferred_size"), 1)
            target_w, target_d = spans if width <= depth else spans[::-1]
            w, d = min(width, target_w*scale), min(depth, target_d*scale)
            if conservative and not specified and width*depth < max(12, target_w*target_d*1.45):
                continue
            if not specified and width <= w+.015 and depth <= d+.015:
                continue
            required = None
            if stair and room["id"] == stair["room_ids_by_level"].get(str(level)):
                p = stair["position"]
                dimensions = stair["opening_dimensions"]
                zones = [(p["x"], p["y"], p["x"] + dimensions["width"], p["y"] + dimensions["depth"])]
                if level < len(rooms_by_level) - 1:
                    zones.append(stair_approach_box(stair))
                if level > 0:
                    zones.append(stair_approach_box(stair, upper=True))
                if preserve_stair_side_passage and stair.get("run_axis", "y") == "y":
                    zones.extend(zone for zone in stair_side_passage_boxes(stair, upper=level > 0)
                                 if box[0] <= zone[0]+.001 and zone[2] <= box[2]+.001)
                required = (
                    max(box[0], min(zone[0] for zone in zones) - .12),
                    max(box[1], min(zone[1] for zone in zones) - .12),
                    min(box[2], max(zone[2] for zone in zones) + .12),
                    min(box[3], max(zone[3] for zone in zones) + .12),
                )
            neighbors = [i for i, other in enumerate(rooms) if i != index and (
                room.get("ensuite_id") == other["id"] or room.get("ensuite_for_room_id") == other["id"]
            )]
            public_hosts = [i for i in halls if _share_door_edge(box, boxes[i])] if (
                len(bathrooms_with_shared_access) >= 2 and room in bathrooms_with_shared_access
            ) else []
            valid = []
            sizes = (specified, specified[::-1]) if specified else ((w, d),)
            proposals = {candidate for sw, sd in sizes if sw <= width+.005 and sd <= depth+.005
                         for candidate in _trim_candidates(box, sw, sd)
                         if not specified or (abs(candidate[2]-candidate[0]-sw) < .01
                                              and abs(candidate[3]-candidate[1]-sd) < .01)}
            for candidate in proposals:
                if required and (candidate[0] > required[0] or candidate[1] > required[1]
                                 or candidate[2] < required[2] or candidate[3] < required[3]):
                    continue
                if any(not _share_door_edge(candidate, boxes[i]) for i in neighbors):
                    continue
                if public_hosts and not any(_share_door_edge(candidate, boxes[i]) for i in public_hosts):
                    continue
                updated = boxes[:index] + [candidate] + boxes[index+1:]
                if (not _connected(updated) or rectangle_cover(enclosed_voids(updated), original_voids)
                        or _area(rectangle_cover(above, updated)) > unsupported+.012):
                    continue
                shared = sum(_share_door_edge(candidate, other) for i, other in enumerate(boxes) if i != index)
                road = {"south": candidate[1], "north": -candidate[3],
                        "east": -candidate[2], "west": candidate[0]}[orientation]
                # Preserve the stair lobby's existing shared access edges.
                old_shared = sum(_share_door_edge(box, other) for i, other in enumerate(boxes) if i != index)
                if required and shared < old_shared:
                    continue
                stair_host = stair["room_ids_by_level"].get(str(level)) if stair else None
                opens_beyond_lobby = any(i != index and other["id"] != stair_host
                                        and _share_door_edge(candidate, boxes[i]) for i, other in enumerate(rooms))
                # A bath trimmed to only share the back of the stair lobby
                # may lose its only usable doorway to the shaft.
                blocked_lobby_edge = room_types is not None and not opens_beyond_lobby
                valid.append((_area([candidate]), blocked_lobby_edge, -shared, road, candidate))
            if valid:
                _, _, _, _, rect = min(valid)
                boxes[index] = rect
                room["position"].update(x=rect[0], y=rect[1])
                room["dimensions"].update(width=round(rect[2]-rect[0], 2), depth=round(rect[3]-rect[1], 2))
                room["width"] = room["dimensions"]["width"]
                room["length"] = room["dimensions"]["depth"]
            elif specified:
                raise ValueError(f"Could not fit the requested {specified[0]:g} × {specified[1]:g} m size for {room['name']}.")
        if level and room_types is None:
            _close_sizing_gaps(rooms, boxes, original, boxes_by_level[level-1], original_voids)
