"""Derive exterior geometry from the same floor polygons, walls and openings as CAD."""

from utils.architectural_concepts import STYLE_PROFILES, enclosed_voids, rectangle_cover, room_rect
from utils.facade_assets import refresh_facade_assets
from utils.upper_floor_projection import EDGE, column_supports, normalize_projection, unsupported_projections

PUBLIC_ROOMS = {"living_room", "dining_room", "drawing_room", "home_office"}
CIRCULATION_ROOMS = {"hallway", "corridor", "stair_lobby", "foyer"}
FACADE_MATERIALS = {
    "plaster": "wall_painted", "brick": "wall_brick", "stone": "concrete",
    "wood_cladding": "wall_wood", "concrete": "concrete",
}
FACADE_COLORS = {
    "white": "#F5F5F5", "cream": "#F5F0E1", "grey": "#9CA3AF", "beige": "#F5CDAD",
    "charcoal": "#374151", "terracotta": "#C2703E", "navy": "#1E3A5F", "sage": "#87A878",
}


def _space_use(room):
    if room.get("open_air"):
        return "outdoor"
    kind = room.get("type")
    if kind in CIRCULATION_ROOMS:
        return "circulation"
    if kind in PUBLIC_ROOMS:
        return "public"
    return "private" if "bedroom" in kind or room.get("ensuite_for_room_id") else "service"


def _box(rect, elevation, height):
    x0, y0, x1, y1 = rect
    return {
        "position": {"x": x0, "y": y0, "z": round(elevation, 3)},
        "dimensions": {"width": round(x1-x0, 3), "depth": round(y1-y0, 3), "height": round(height, 3)},
    }


def _roof_footprint(floor, plot, default_thickness):
    """Include wall caps at covered room edges, clipped at the site boundary."""
    covered = [room_rect(room) for room in floor["rooms"] if not room.get("open_air")]
    thickness = {room["id"]: default_thickness / 2 for room in floor["rooms"]}
    for wall in floor["walls"]:
        if wall.get("type") == "exterior":
            for room_id in wall.get("connected_rooms", []):
                thickness[room_id] = max(thickness.get(room_id, 0), wall.get("thickness", default_thickness) / 2)
    faces = []
    for room in floor["rooms"]:
        if room.get("open_air"):
            continue
        x0, y0, x1, y1 = room_rect(room)
        half = thickness[room["id"]]
        faces.append((max(0, round(x0-half, 3)), max(0, round(y0-half, 3)),
                      min(plot["width"], round(x1+half, 3)), min(plot["depth"], round(y1+half, 3))))
    return covered, faces


def _facade(doc, profile):
    _, _, color, material, fin_depth, canopy_depth, _ = profile
    walls = {w["id"]: w for f in doc["floors"] for w in f["walls"]}
    ground = doc["floors"][0]
    entrance = next((door for door in ground["doors"] if door.get("type") == "main_entrance"), None)
    plot = doc["site"]["plot"]
    details = []

    def detail(kind, wall, center, along, out, z, height, level, side=None):
        side = side or wall.get("side")
        if side not in {"north", "south", "east", "west"} or out < .12:
            return
        a = wall["start"]
        outer = wall.get("thickness", .20)/2
        if side in {"north", "south"}:
            edge = a["y"]
            limit = plot["depth"]-edge if side == "north" else edge
            out = min(out, limit-.03)
            y = edge+outer-.02 if side == "north" else edge-outer+.02-out
            rect = (center-along/2, y, center+along/2, y+out)
        else:
            edge = a["x"]
            limit = plot["width"]-edge if side == "east" else edge
            out = min(out, limit-.03)
            x = edge+outer-.02 if side == "east" else edge-outer+.02-out
            rect = (x, center-along/2, x+out, center+along/2)
        if out < .12 or rect[0] < 0 or rect[1] < 0 or rect[2] > plot["width"] or rect[3] > plot["depth"]:
            return
        details.append({"kind": kind, "wall_id": wall["id"], "level": level, **_box(tuple(round(v, 3) for v in rect), z, height)})

    if entrance and (wall := walls.get(entrance.get("wall_id"))):
        side = entrance.get("wall_side")
        axis = "x" if side in {"south", "north"} else "y"
        p = entrance["position"]
        top = p["z"]+entrance["height"]+.12
        occupied_span = [window for window in ground["windows"] if window.get("wall_id") == wall["id"]
                         and window["position"]["z"]-.06 <= top <= window["position"]["z"]+window["height"]+.06]
        if not any(abs(w["position"][axis]-p[axis]) < (w["width"]+entrance["width"]+.50)/2 for w in occupied_span):
            detail("canopy", wall, p[axis], entrance["width"]+.45, canopy_depth, top, .16, 0, side)

    road = doc["site"]["road"]["side"]
    for floor in doc["floors"]:
        for window in floor["windows"]:
            wall = walls.get(window.get("wall_id"))
            if not wall or wall.get("side") != road or window["width"] < 1.6:
                continue
            axis = "x" if road in {"south", "north"} else "y"
            edge = window["position"][axis]+window["width"]/2
            for offset in (.19, .38) if fin_depth >= .38 else (.19,):
                center = edge+offset
                if center+.07 >= max(wall["start"][axis], wall["end"][axis])-.05:
                    continue
                if any(o.get("wall_id") == wall["id"] and abs(o["position"][axis]-center) < o["width"]/2+.12
                       for o in floor["doors"]+floor["windows"]):
                    continue
                detail("fin", wall, center, .09, fin_depth, window["position"]["z"]-.08,
                       window["height"]+.16, floor["level"])
    style = doc["project"].get("style")
    classic = style in {"classic", "mediterranean"}
    for floor in doc["floors"]:
        for window in floor["windows"]:
            wall = walls.get(window.get("wall_id"))
            if not wall or wall.get("side") != road or window["width"] < .85:
                continue
            axis = "x" if road in {"south", "north"} else "y"
            p = window["position"]
            top = p["z"] + window["height"] + .06
            if top + .13 > floor["elevation"] + floor["floor_height"] - .12:
                continue
            if any(o.get("wall_id") == wall["id"] and o is not window and
                   abs(o["position"][axis]-p[axis]) < (o["width"]+window["width"])/2+.12
                   for o in floor["doors"]+floor["windows"]):
                continue
            detail("lintel" if classic else "sunshade", wall, p[axis], window["width"]+.12,
                   .16 if classic else min(.6, fin_depth*1.45), top, .12, floor["level"])
            if classic and p["z"] > floor["elevation"]+.2:
                detail("sill", wall, p[axis], window["width"]+.12, .18, p["z"]-.1, .09, floor["level"])
    return {"color": color, "material": material, "details": details,
            "trim": [.72,.62,.49] if classic else [.16,.19,.21] if style in {"modern","minimalist","industrial"}
                    else [.33,.28,.22]}


def refresh_architectural_envelope(doc, report):
    architecture = doc.get("architecture")
    floors = doc.get("floors", [])
    if not isinstance(architecture, dict) or not floors or any(not f["rooms"] for f in floors):
        return
    wanted = architecture.get("requested_strategy")
    if wanted and wanted != architecture.get("layout_strategy"):
        report["warnings"].append(
            f"The {wanted.replace('_', ' ')} concept did not fit the site and room program. "
            f"The validated plan uses {architecture['layout_strategy'].replace('_', ' ')} circulation."
        )
    roof = doc.get("roof", {})
    style = doc.get("project", {}).get("style")
    profile = STYLE_PROFILES.get(style) or {
        "modern": ("flat", None, "#E9E5DF", "wall_painted", .20, 1.05, 1),
        "minimalist": ("flat", None, "#F4F0EC", "wall_painted", .15, .85, 1),
        "classic": ("hip", None, "#E8D6BD", "wall_painted", .17, .85, 1),
        "industrial": ("flat", None, "#A59B91", "wall_brick", .32, 1.0, 1),
    }.get(style)
    architecture["facade"] = _facade(doc, profile) if profile else {
        "material": "wall_painted", "color": "#E9E5DF", "details": [],
    }
    choices = doc.get("design_preferences", {})
    facade = architecture["facade"]
    facade["material"] = FACADE_MATERIALS.get(choices.get("wall_material"), facade["material"])
    facade["color"] = FACADE_COLORS.get(choices.get("exterior_color"), facade["color"])
    architecture["floors"] = []
    architecture["balconies"] = []
    architecture["roof_sections"] = []
    architecture["open_areas"] = []
    architecture["projection_supports"] = []
    intent = architecture.get("upper_projection")
    if intent is not None:
        try:
            intent = normalize_projection(intent, doc.get("site", {}).get("road", {}).get("side", "south"))
        except ValueError as exc:
            report["critical_errors"].append(str(exc))
            intent = {"mode": "none"}
    wet_aligned, wet_count = 0, 0
    room_lookup = {r["id"]: str(r.get("type", "")) for f in floors for r in f["rooms"]}
    door_types = {frozenset(room_lookup[rid] for rid in d.get("connected_room_ids", []) if rid in room_lookup)
                  for f in floors for d in f["doors"]}
    architecture.setdefault("adjacency_preferences", [])
    architecture["adjacency_matched"] = sum(frozenset(pair) in door_types for pair in architecture["adjacency_preferences"])
    footprints = [[room_rect(r) for r in f["rooms"]] for f in floors]
    plot = doc["site"]["plot"]
    wall_thickness = doc["building"].get("wall_thickness", .20)
    roof_footprints = [_roof_footprint(floor, plot, wall_thickness) for floor in floors]
    upper_coverage = [
        wall_faces + [room_rect(room) for room in floor["rooms"] if room.get("open_air")]
        for floor, (_, wall_faces) in zip(floors, roof_footprints)
    ]
    slab = doc["building"].get("slab_thickness", .22)
    for index, (floor, footprint) in enumerate(zip(floors, footprints)):
        elevation, height, level = floor["elevation"], floor["floor_height"], floor["level"]
        lower = [room_rect(r) for r in floors[index-1]["rooms"] if not r.get("open_air")] if index else []
        covered_rooms, wall_faces = roof_footprints[index]
        by_room = {r["id"]: r for r in floor["rooms"]}
        projection, unsupported = unsupported_projections(footprint, lower, intent, index) if index else ([], [])
        if index:
            wet_below = [room_rect(r) for r in floors[index-1]["rooms"] if "bathroom" in str(r.get("type"))]
            for room in floor["rooms"]:
                if "bathroom" in str(room.get("type")):
                    wet_count += 1
                    x0, y0, x1, y1 = room_rect(room)
                    wet_aligned += any(min(x1,b[2])-max(x0,b[0]) >= .5 and min(y1,b[3])-max(y0,b[1]) >= .5 for b in wet_below)
        for rect in unsupported:
            x0, y0, x1, y1 = rect
            affected = [r["name"] if r.get("name") else r["id"] for r in floor["rooms"]
                        if min(x1, room_rect(r)[2])-max(x0, room_rect(r)[0]) > .015
                        and min(y1, room_rect(r)[3])-max(y0, room_rect(r)[1]) > .015]
            label = f" ({', '.join(affected)})" if affected else ""
            report["critical_errors"].append(f"Floor {level} has an unsupported projection at ({x0}, {y0}){label}.")
        if index == 1 and intent and intent["mode"] != "none" and not unsupported:
            axis, _ = EDGE[intent["side"]]
            depth = max((r[axis+2]-r[axis] for r in projection), default=0)
            if depth < intent["reach"]-.035:
                report["critical_errors"].append("The requested upper-floor projection does not fit this layout.")
            elif intent["mode"] == "columns":
                try:
                    architecture["projection_supports"] = column_supports(
                        projection, intent, elevation, float(doc.get("building", {}).get("slab_thickness", .22)),
                        doc.get("exterior", {}).get("entrance_path", {}),
                    )
                except ValueError as exc:
                    report["critical_errors"].append(str(exc))
        architecture["floors"].append({
            "level": level,
            "zones": {key: [r["id"] for r in floor["rooms"] if _space_use(r) == key]
                      for key in ("public", "private", "service", "circulation", "outdoor")},
            "volumes": [_box(r, elevation, height) for r in rectangle_cover(covered_rooms)],
            "setbacks": [_box(r, elevation, height) for r in rectangle_cover(lower, footprint)],
            "projections": [_box(r, elevation, height) for r in projection],
        })
        # The exposed deck and upper storey must use the same wall-face
        # boundary. Subtracting only upper room rectangles left thin "roofs"
        # at aligned facades and replaced the wall finish with concrete.
        has_upper = index < len(floors)-1
        # A higher cantilever cannot replace the deck at this storey.
        above = upper_coverage[index+1] if has_upper else []
        roof_rects = rectangle_cover(wall_faces, above)
        roof_bounds = (
            min(r[0] for r in roof_rects), min(r[1] for r in roof_rects),
            max(r[2] for r in roof_rects), max(r[3] for r in roof_rects),
        ) if roof_rects else None
        for r in roof_rects:
            roof_type = "flat" if has_upper else roof.get("type", "flat")
            roof_height = slab if has_upper else max(.18, roof.get("height", .22))
            overhang = 0
            if not has_upper and len(roof_rects) == 1 and len(covered_rooms) == len(footprint):
                overhang = max(0, min(roof.get("overhang", 0), r[0], r[1], plot["width"]-r[2], plot["depth"]-r[3]))
            if roof_type in {"gable", "hip", "shed"}:
                span = min(roof_bounds[2]-roof_bounds[0], roof_bounds[3]-roof_bounds[1])
                roof_height = min(roof_height, .65*(span+2*overhang))
            section = {
                "level": level, "type": roof_type,
                "material": "concrete_slab" if has_upper else roof.get("material", "concrete_slab"),
                "overhang": round(overhang, 3),
                **_box(r, elevation+height-(slab if has_upper else 0), roof_height),
            }
            if roof_type in {"gable", "hip", "shed"} and len(roof_rects) > 1:
                section["pitch_bounds"] = list(roof_bounds)
            architecture["roof_sections"].append(section)
        for void in enclosed_voids(footprint):
            exposed_roof = bool(index and not rectangle_cover([void], lower))
            if not exposed_roof:
                report["critical_errors"].append(
                    f"Floor {level} encloses an unclassified space at ({void[0]:g}, {void[1]:g}) m. "
                    "Assign it a purpose and access, or remove the enclosing layout gap."
                )
            architecture["open_areas"].append({
                "level": level, "type": "roof_below" if exposed_roof else "unclassified",
                **_box(void, elevation, .001),
            })
        for room_id, room in by_room.items():
            if not room.get("open_air") or room["type"] not in {"balcony", "terrace"}:
                continue
            guards = [w["id"] for w in floor["walls"] if w.get("role") == "balcony_guard" and room_id in w["connected_rooms"]]
            door = next((d for d in floor["doors"] if room_id in d.get("connected_room_ids", [])
                         and any(rid != room_id and rid in by_room and not by_room[rid].get("open_air")
                                 for rid in d.get("connected_room_ids", []))), None)
            if not guards or not door:
                report["critical_errors"].append(f"Balcony '{room_id}' requires an open guarded edge and direct interior access.")
                continue
            rect = room_rect(room)
            peers = [room_rect(r) for r in floor["rooms"] if not r.get("open_air")]
            footprint_bounds = (min(r[0] for r in peers), min(r[1] for r in peers),
                                max(r[2] for r in peers), max(r[3] for r in peers)) if peers else rect
            architecture["balconies"].append({
                "room_id": room_id, "level": level, "door_id": door["id"], "guard_wall_ids": guards,
                "configuration": "projecting" if rectangle_cover([rect], [footprint_bounds]) else "recessed",
                **_box(rect, elevation, .22),
            })
    architecture["wet_core_alignment"] = round(wet_aligned / wet_count, 3) if wet_count else 1
    if not report["critical_errors"]:
        refresh_facade_assets(doc)
