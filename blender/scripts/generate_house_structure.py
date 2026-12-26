"""Foundation, slabs, and wall construction."""

import argparse
import json
import math
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from generate_house_runtime import (
    BLENDER_ROOT,
    SCRIPT_DIR,
    bpy,
    export_glb,
    import_asset,
    mathutils,
    place_furniture,
)

from generate_house_materials import (
    apply_box_uv_mapping, apply_ceiling_finish, catalog_texture_material, charcoal_stair_rail_material,
    create_pbr_material, hex_to_rgb,
)

def build_foundation_and_patio(rooms: List[Dict[str, Any]], volumes=None) -> List[Any]:
    """
    Creates the ground-floor foundation and landscape.  Patios/driveways are
    generated only from explicit canonical exterior definitions.
    """
    if bpy is None or not rooms:
        return []

    created_objs = []
    min_x, max_x = float("inf"), float("-inf")
    min_y, max_y = float("inf"), float("-inf")

    for r in rooms:
        b = r.get("bounds", {})
        x, y = b.get("x", 0.0), b.get("y", 0.0)
        w, d = b.get("width", 4.0), b.get("depth", 4.0)
        min_x = min(min_x, x)
        max_x = max(max_x, x + w)
        min_y = min(min_y, y)
        max_y = max(max_y, y + d)

    hw = max_x - min_x
    hd = max_y - min_y
    cx = (min_x + max_x) / 2.0
    cy = (min_y + max_y) / 2.0

    concrete_mat = create_pbr_material("mat_foundation_podium", "concrete")
    grass_mat = create_pbr_material("mat_landscape_grass", "grass")

    # 0. Surrounding Lush Garden Lawn (elevation: top at -0.22 to prevent z-fighting)
    lawn_w = max(hw * 2.2, 50.0)
    lawn_d = max(hd * 2.2, 50.0)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, -0.30))
    lawn = bpy.context.active_object
    lawn.name = "Lush_Garden_Ground"
    lawn.scale = (lawn_w, lawn_d, 0.16)
    if grass_mat:
        lawn.data.materials.append(grass_mat)
    apply_box_uv_mapping(lawn, tile_meters=3.5)
    created_objs.append(lawn)

    if volumes:
        for index, volume in enumerate(volumes):
            p, d = volume["position"], volume["dimensions"]
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(p["x"]+d["width"]/2, p["y"]+d["depth"]/2, -.26))
            base = bpy.context.active_object
            base.name = f"Architectural_Foundation_{index}"
            base.scale = (d["width"], d["depth"], .10)
            if concrete_mat:
                base.data.materials.append(concrete_mat)
            apply_box_uv_mapping(base, tile_meters=1.5)
            created_objs.append(base)
        return created_objs

    # 1. Main Foundation Slab (podium top at -0.02)
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, -0.12))
    base = bpy.context.active_object
    base.name = "Architectural_Foundation_Podium"
    base.scale = (hw + 1.8, hd + 1.8, 0.20)
    if concrete_mat:
        base.data.materials.append(concrete_mat)
    apply_box_uv_mapping(base, tile_meters=1.5)
    created_objs.append(base)

    return created_objs


# ─── Room Floors ──────────────────────────────────────────────────────────────

def ceiling_panels(bounds, openings):
    """Tile one lower room, cutting only the next landing's stair voids."""
    x, y = bounds["x"], bounds["y"]
    panels = [(x, y, x + bounds["width"], y + bounds["depth"])]
    for opening in openings:
        p, d = opening["position"], opening["dimensions"]
        remaining = []
        for a, b, c, e in panels:
            left, bottom = max(a, p["x"]), max(b, p["y"])
            right = min(c, p["x"] + d.get("width", d.get("w", 0)))
            top = min(e, p["y"] + d.get("depth", d.get("d", 0)))
            if right <= left or top <= bottom:
                remaining.append((a, b, c, e))
                continue
            remaining.extend([(a,b,left,e), (right,b,c,e),
                              (left,b,right,bottom), (left,top,right,e)])
        panels = [(a,b,c,e) for a,b,c,e in remaining if c-a > .0001 and e-b > .0001]
    return panels


def deck_infill(bounds, upper_rooms, decks):
    """Fill the strip between room-centred slab edges and exterior wall faces."""
    cuts = [{"position": r["bounds"], "dimensions": r["bounds"]} for r in upper_rooms]
    return ceiling_panels(bounds, cuts + decks)


def build_lower_ceilings(rooms, openings, thickness, color, sections):
    elevations = {int(r["floor_level"]): r["bounds"]["z"] for r in rooms
                  if "floor_level" in r and "z" in r.get("bounds", {})}
    for room in rooms:
        level = int(room.get("floor_level", 0))
        if level+1 not in elevations or room.get("open_air") or room.get("type") in {"balcony", "terrace"}:
            continue
        holes = [o for o in openings if o["floor_level"] == level+1]
        # The plaster face sits 6 mm below both slab and exposed deck.
        z = elevations[level+1] - thickness - .006
        if sections is not None:
            upper = [r for r in rooms if r.get("floor_level") == level+1]
            decks = [s for s in sections if s["level"] == level]
            for index, (x0, y0, x1, y1) in enumerate(deck_infill(room["bounds"], upper, decks + holes)):
                bpy.ops.mesh.primitive_cube_add(size=1, location=(
                    (x0+x1)/2, (y0+y1)/2, elevations[level+1]-thickness/2))
                part = bpy.context.active_object
                part.name = f"Roof_Infill_L{level}_{room['id']}_{index}"
                part.scale = (x1-x0, y1-y0, thickness)
                part["archgen_floor_level"] = level
                part.data.materials.append(create_pbr_material("mat_roof_concrete", "concrete"))
                apply_box_uv_mapping(part)
        verts, faces = [], []
        for a,b,c,d in ceiling_panels(room["bounds"], holes):
            start = len(verts)
            verts.extend([(a,b,z), (a,d,z), (c,d,z), (c,b,z)])
            faces.append(tuple(range(start, start+4)))
        if not faces:
            continue
        name = f"Roof_Ceiling_L{level}_{room['id']}"
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        obj["archgen_floor_level"] = level
        obj["archgen_room_id"] = room["id"]
        apply_ceiling_finish(obj, color)
        apply_box_uv_mapping(obj, tile_meters=1.5)


def build_floor_slab(
    rooms: List[Dict[str, Any]],
    slab_thickness: float = 0.2,
    stair_openings: Optional[List[Dict[str, Any]]] = None,
    ceiling_color: Optional[str] = None,
) -> List[Any]:
    """Procedurally builds room floor slabs with customized PBR materials and clean UV tiling."""
    if bpy is None:
        return []

    floor_objects = []
    for room in rooms:
        bounds = room.get("bounds", {})
        x, y = bounds.get("x", 0.0), bounds.get("y", 0.0)
        w, d = bounds.get("width", 4.0), bounds.get("depth", 4.0)
        room_type = str(room.get("type", "general")).lower()

        cx = x + (w / 2.0)
        cy = y + (d / 2.0)
        elevation = float(bounds.get("z", room.get("elevation", 0.0)))
        room_level = int(room.get("floor_level", 0))
        # Keep the ceiling underside at its original elevation. The upper
        # floor finish clears the coplanar top of the walls below by 3 mm.
        finish_lift = 0.003 if room_level > 0 else 0.0
        cz = elevation - (slab_thickness - finish_lift) / 2.0

        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
        slab = bpy.context.active_object
        slab.name = f"Floor_L{room.get('floor_level', 0)}_{room.get('id', 'room')}"
        slab.scale = (w, d, slab_thickness + finish_lift)
        slab["archgen_room_id"] = room.get("id", "")
        slab["archgen_floor_level"] = room_level

        # Upper slabs must have a real opening over the stair flight.  Apply a
        # cutter to every room slab intersected by that floor's vertical core;
        # this also works when the opening crosses a room boundary.
        for opening_index, opening in enumerate(stair_openings or []):
            opening_level = int(opening.get("floor_level", room_level))
            if opening_level != room_level:
                continue
            opos = opening.get("position", {})
            odim = opening.get("dimensions", {})
            ox = float(opos.get("x", 0.0))
            oy = float(opos.get("y", 0.0))
            ow = float(odim.get("width", odim.get("w", 0.0)))
            od = float(odim.get("depth", odim.get("d", 0.0)))
            if ow <= 0.0 or od <= 0.0:
                continue
            ix0, iy0 = max(x, ox), max(y, oy)
            ix1, iy1 = min(x + w, ox + ow), min(y + d, oy + od)
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            bpy.ops.mesh.primitive_cube_add(
                size=1.0,
                location=((ix0 + ix1) / 2.0, (iy0 + iy1) / 2.0, cz),
            )
            cutter = bpy.context.active_object
            cutter.name = f"_StairOpening_L{room_level}_{opening_index}_{room.get('id', 'room')}"
            # Use the approved opening. Extend only past the slab's outside
            # edges so the boolean never cuts an extra strip of landing floor.
            cut_x0 = ox if ox > x else x - .02
            cut_y0 = oy if oy > y else y - .02
            cut_x1 = ox + ow if ox + ow < x + w else x + w + .02
            cut_y1 = oy + od if oy + od < y + d else y + d + .02
            cutter.location.x = (cut_x0 + cut_x1) / 2
            cutter.location.y = (cut_y0 + cut_y1) / 2
            cutter.scale = (cut_x1 - cut_x0, cut_y1 - cut_y0, slab_thickness * 3.0)
            cutter["archgen_floor_level"] = room_level
            cutter["archgen_stair_opening"] = True
            cutter["archgen_stair_opening_id"] = str(opening.get("id") or f"stair_opening_{opening_index}")
            cutter["archgen_serves_stair_id"] = str(opening.get("serves_stair_id") or "")
            modifier = slab.modifiers.new(name=f"StairOpening_{opening_index}", type='BOOLEAN')
            modifier.operation = 'DIFFERENCE'
            modifier.object = cutter
            modifier.solver = 'EXACT'
            cutter.hide_render = True
            cutter.display_type = 'WIRE'

        flooring = room.get("flooring", {})
        pattern = str(flooring.get("material", "")).lower()
        color = flooring.get("color", [0.8, 0.75, 0.7])

        if "tile" in pattern or "mosaic" in pattern or "bath" in room_type or "kitchen" in room_type or "toilet" in room_type:
            mat = create_pbr_material("mat_floor_tile_shared", "tile", color)
            tile_scale = 1.2
        elif "marble" in pattern or "dining" in room_type or "foyer" in room_type:
            mat = create_pbr_material("mat_floor_marble_shared", "marble", color)
            tile_scale = 1.5
        else:
            mat = create_pbr_material("mat_floor_wood_shared", "wood", color)
            tile_scale = 1.5

        if mat:
            slab.data.materials.append(mat)

        if room_level > 0:
            apply_ceiling_finish(slab, ceiling_color)
        apply_box_uv_mapping(slab, tile_meters=tile_scale)
        floor_objects.append(slab)

    return floor_objects


def _normalized_wall_config(value: Any) -> Dict[str, Any]:
    """Return a small, renderer-safe wall style dictionary."""
    if isinstance(value, str) and value.strip():
        return {"pattern": value.strip().lower(), "color": [0.93, 0.91, 0.88]}
    if not isinstance(value, dict):
        return {}
    nested = value.get("walls") or value.get("wall")
    if isinstance(nested, dict):
        value = nested
    pattern = str(value.get("pattern") or value.get("material") or value.get("style") or "").strip().lower()
    color = value.get("color")
    if isinstance(color, str):
        color = hex_to_rgb(color)
    if not isinstance(color, (list, tuple)) or len(color) < 3:
        color = [0.93, 0.91, 0.88]
    return {"pattern": pattern or "plain", "color": list(color[:3])}


def _select_house_wall_config(
    rooms: List[Dict[str, Any]], configured: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Choose one default wall finish for the complete house."""
    explicit = _normalized_wall_config(configured)
    if explicit:
        return explicit

    configs = []
    pattern_counts: Dict[str, int] = {}
    for room in rooms:
        cfg = _normalized_wall_config(room.get("walls", {}))
        if not cfg:
            continue
        configs.append(cfg)
        pattern = cfg["pattern"]
        pattern_counts[pattern] = pattern_counts.get(pattern, 0) + 1
    if not configs:
        return {"pattern": "plain", "color": [0.93, 0.91, 0.88]}

    # max() keeps the first-seen pattern when counts tie, making selection
    # deterministic without allowing each room to restyle its own walls.
    winning_pattern = max(pattern_counts, key=pattern_counts.get)
    return next(cfg for cfg in configs if cfg["pattern"] == winning_pattern)


def _wall_material_from_config(config: Dict[str, Any], name: str) -> Any:
    cfg = _normalized_wall_config(config)
    pattern, color = cfg.get("pattern", "plain"), cfg.get("color")
    if "brick" in pattern:
        return create_pbr_material(name, "wall_brick", color)
    if any(token in pattern for token in ("wood", "slat", "panel")):
        return create_pbr_material(name, "wall_wood", color)
    if "paint" in pattern:
        return create_pbr_material(name, "wall_painted", color)
    return create_pbr_material(name, "wall", color, roughness=0.82)


def _wall_specific_override(wall_data: Dict[str, Any]) -> Dict[str, Any]:
    """Read an intentional per-wall override without using room defaults."""
    for key in ("material_override", "wall_material", "style_override"):
        cfg = _normalized_wall_config(wall_data.get(key))
        if cfg:
            return cfg
    return {}


def _covers_wall_end(spans, start, end):
    for lo, hi in sorted(spans):
        if lo > start + .0001:
            return False
        start = max(start, hi)
        if start >= end - .0001:
            return True
    return False


def _wall_segments_at_junctions(walls, default_thickness):
    """Allocate each corner or T joint to one wall, keeping faces disjoint."""
    segments = {}
    epsilon = .011
    outward = {"south": (1, -1), "north": (1, 1), "west": (0, -1), "east": (0, 1)}
    for index, wall in enumerate(walls):
        if wall.get("role") == "balcony_guard":
            continue
        a, b = wall.get("start", {}), wall.get("end", {})
        x1, y1 = float(a.get("x", 0)), float(a.get("y", 0))
        x2, y2 = float(b.get("x", 0)), float(b.get("y", 0))
        axis = 0 if abs(x2-x1) >= abs(y2-y1) else 1
        lo, hi = sorted((x1, x2) if axis == 0 else (y1, y2))
        if hi-lo <= .01:
            continue
        segments[index] = {
            "axis": axis, "lo": lo, "hi": hi, "fixed": y1 if axis == 0 else x1,
            "z": float(a.get("z", wall.get("position", {}).get("z", 0))),
            "half": float(wall.get("thickness", default_thickness))/2,
            "height": wall.get("height", wall.get("dimensions", {}).get("height")),
            "priority": (wall.get("type") == "exterior", axis == 0),
            "outward": outward.get(wall.get("side")) if wall.get("type") == "exterior" else None,
        }
    result = {}
    for index, segment in segments.items():
        peers = [p for i,p in segments.items() if i != index and abs(p["z"]-segment["z"]) < epsilon]
        ends, caps = [], set()
        for end, sign in (("lo", -1), ("hi", 1)):
            edge = segment[end]
            joints = [p for p in peers if p["axis"] != segment["axis"]
                      and abs(p["fixed"]-edge) < epsilon
                      and p["lo"]-epsilon <= segment["fixed"] <= p["hi"]+epsilon]
            inline = any(p["axis"] == segment["axis"] and abs(p["fixed"]-segment["fixed"]) < epsilon
                         and (p["lo"] < edge-epsilon if sign < 0 else p["hi"] > edge+epsilon)
                         and p["lo"]-epsilon <= edge <= p["hi"]+epsilon for p in peers)
            receiving = [p for p in joints if p["priority"] > segment["priority"] or (
                not inline and p["priority"][0] == segment["priority"][0]
                and p["lo"] + epsilon < segment["fixed"] < p["hi"] - epsilon
            )]
            if receiving:
                fit = min(p["fixed"]+p["half"] for p in receiving) if sign < 0 else max(
                    p["fixed"]-p["half"] for p in receiving)
            elif joints and not inline:
                fit = min(p["fixed"]-p["half"] for p in joints) if sign < 0 else max(
                    p["fixed"]+p["half"] for p in joints)
                if any(p["outward"] == (segment["axis"], sign) for p in joints):
                    caps.add((segment["axis"], sign))
            else:
                fit = edge
            ends.append(fit)
        result[index] = (*ends, caps, set())

    # Separately exported wall meshes can pull apart slightly during Draco
    # quantization. Seal aligned butt joints with a recessed overlap on one side.
    for index, segment in segments.items():
        lo, hi, caps, joins = result[index]
        for next_index, peer in segments.items():
            if (next_index == index or peer["axis"] != segment["axis"]
                    or peer["height"] != segment["height"]
                    or any(abs(peer[key]-segment[key]) > .0001 for key in ("fixed", "z", "half"))):
                continue
            next_lo, next_hi, next_caps, next_joins = result[next_index]
            if not -.0001 <= next_lo-hi < epsilon or next_hi <= hi + .01:
                continue
            seam = (hi+next_lo)/2
            result[index] = (lo, seam, caps, joins | {1})
            result[next_index] = (seam, next_hi, next_caps, next_joins)
            break

    # Test the fitted ends against perpendicular wall faces. This also catches
    # authored partitions that already stop at the face, short of the centreline.
    fitted = result.copy()
    for index, segment in segments.items():
        lo, hi, caps, joins = fitted[index]
        ends = {-1: lo, 1: hi}
        across_lo = segment["fixed"] - segment["half"]
        across_hi = segment["fixed"] + segment["half"]
        for sign, edge in ends.items():
            spans_by_face = {}
            for peer_index, peer in segments.items():
                if (peer["axis"] == segment["axis"] or abs(peer["z"] - segment["z"]) > .0001
                        or (peer["height"] is not None and segment["height"] is not None
                            and float(peer["height"]) < float(segment["height"]) - .0001)):
                    continue
                peer_lo, peer_hi, _, _ = fitted[peer_index]
                if peer_lo >= across_hi or peer_hi <= across_lo:
                    continue
                face = peer["fixed"] - sign * peer["half"]
                if -.0001 <= sign * (face - edge) < epsilon:
                    spans_by_face.setdefault(face, []).append((peer_lo, peer_hi))
            faces = [face for face, spans in spans_by_face.items()
                     if _covers_wall_end(spans, across_lo, across_hi)]
            if faces:
                ends[sign] = min(faces, key=lambda face: abs(face - edge))
                joins = joins | {sign}
        result[index] = (ends[-1], ends[1], caps, joins)
    return result


def _build_joined_wall(center, horizontal, length, thickness, height, joins):
    """Make a closed wall mesh with a recessed extension at each joined end."""
    half_width, half_height = thickness/2, height/2
    recess = min(.002, half_width/2, half_height/2)
    rings = [(-length/2, half_width, half_height), (length/2, half_width, half_height)]
    if -1 in joins:
        rings[:0] = [(-length/2-.004, half_width-recess, half_height-recess),
                     (-length/2, half_width-recess, half_height-recess)]
    if 1 in joins:
        rings.extend([(length/2, half_width-recess, half_height-recess),
                      (length/2+.004, half_width-recess, half_height-recess)])
    vertices = []
    for along, width, rise in rings:
        for cross, z in ((-width, -rise), (width, -rise), (width, rise), (-width, rise)):
            vertices.append((along, cross, z) if horizontal else (cross, along, z))
    last = 4 * (len(rings) - 1)
    faces = [(3, 2, 1, 0), tuple(range(last, last+4))]
    for base in range(0, last, 4):
        for index in range(4):
            a, b = base+index, base+(index+1)%4
            faces.append((a, b, b+4, a+4))
    if not horizontal:
        faces = [tuple(reversed(face)) for face in faces]
    mesh = bpy.data.meshes.new("JoinedWallMesh")
    mesh.from_pydata(vertices, [], faces)
    wall = bpy.data.objects.new("JoinedWall", mesh)
    bpy.context.collection.objects.link(wall)
    wall.location = center
    return wall


def build_walls_from_network(
    walls: List[Dict[str, Any]], rooms: List[Dict[str, Any]], wall_height: float = 2.8,
    default_thickness: float = 0.20, default_wall_config: Optional[Dict[str, Any]] = None,
    facade: Optional[Dict[str, Any]] = None,
) -> List[Any]:
    """Build the approved wall network exactly once; never infer it from rooms."""
    if bpy is None:
        return []
    house_wall_cfg = _select_house_wall_config(rooms, default_wall_config)
    default_mat = _wall_material_from_config(house_wall_cfg, "mat_house_wall_shared")
    facade_mat = create_pbr_material(
        "mat_facade_exterior", facade["material"], hex_to_rgb(facade["color"]),
    ) if facade else None
    level_base_z: Dict[int, float] = {}
    for w in walls:
        st = w.get("start", {})
        bz = float(st.get("z", w.get("position", {}).get("z", 0.0)))
        lvl = int(w.get("floor_level", round(bz / max(wall_height, 0.1))))
        if lvl not in level_base_z or bz < level_base_z[lvl]:
            level_base_z[lvl] = bz
    sorted_levels = sorted(level_base_z.keys())
    junctions = _wall_segments_at_junctions(walls, default_thickness)
    result = []
    for index, wall_data in enumerate(walls):
        start, end = wall_data.get("start", {}), wall_data.get("end", {})
        x1, y1 = float(start.get("x", 0.0)), float(start.get("y", 0.0))
        x2, y2 = float(end.get("x", 0.0)), float(end.get("y", 0.0))
        base_z = float(start.get("z", wall_data.get("position", {}).get("z", 0.0)))
        length = math.hypot(x2 - x1, y2 - y1)
        if length <= 0.01:
            print(f"[ERROR] Skipping zero-length canonical wall '{wall_data.get('id')}'.")
            continue
        thickness = float(wall_data.get("thickness", default_thickness))
        height = min(float(wall_data.get("height", wall_height)), wall_height)
        level = int(wall_data.get("floor_level", round(base_z / max(wall_height, 0.1))))
        guard = wall_data.get("role") == "balcony_guard"
        if wall_height > 1.8 and not guard:
            higher_levels = [lvl for lvl in sorted_levels if lvl > level and level_base_z[lvl] > base_z + 0.1]
            if higher_levels:
                height = max(height, level_base_z[higher_levels[0]] - base_z)
        horizontal = abs(x2 - x1) >= abs(y2 - y1)
        center = ((x1 + x2) / 2.0, (y1 + y2) / 2.0)
        caps = set()
        joins = set()
        if index in junctions:
            lo, hi, caps, joins = junctions[index]
            if hi-lo <= .006:
                # The receiving wall covers this short return entirely.
                continue
            length = hi-lo
            along = (lo+hi)/2
            center = (along, center[1]) if horizontal else (center[0], along)
        if guard:
            wall = _build_balcony_rail(center, horizontal, length, base_z, height)
        elif joins:
            wall = _build_joined_wall((*center, base_z + height / 2.0), horizontal, length, thickness, height, joins)
        else:
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(*center, base_z + height / 2.0))
            wall = bpy.context.active_object
            wall.scale = (length, thickness, height) if horizontal else (thickness, length, height)
        wall_id = str(wall_data.get("id") or f"wall_{index + 1:03d}")
        wall.name = f"Wall_L{level}_{wall_id}"
        wall["archgen_wall_id"] = wall_id
        wall["archgen_floor_level"] = level
        wall["archgen_connected_rooms"] = ",".join(str(v) for v in wall_data.get("connected_rooms", []))
        wall["archgen_wall_vertical"] = not horizontal
        wall["archgen_wall_length"] = length
        wall["archgen_wall_thickness"] = thickness
        wall["archgen_wall_height"] = height
        wall["archgen_wall_base_z"] = base_z

        override = _wall_specific_override(wall_data)
        material = (
            _wall_material_from_config(override, f"mat_wall_override_{wall_id}")
            if override else default_mat
        )
        if guard:
            wall["archgen_balcony_guard"] = True
        elif material:
            wall.data.materials.append(material)
        apply_box_uv_mapping(wall, tile_meters=1.8)
        outward = {"south": (1, -1), "north": (1, 1), "west": (0, -1), "east": (0, 1)}
        face = outward.get(wall_data.get("side"))
        exterior_face = face if not guard and wall_data.get("type") == "exterior" else None
        if exterior_face:
            # Store directions in the exported Y-up coordinate system.
            def viewer_direction(direction):
                axis, sign = direction
                return ("p" if (sign if axis == 0 else -sign) > 0 else "n") + ("x" if axis == 0 else "z")

            wall["archgen_wall_exterior_face"] = viewer_direction(exterior_face)
            wall["archgen_wall_exterior_returns"] = ",".join(sorted(map(viewer_direction, caps)))
        if facade_mat and exterior_face and not override:
            slot = len(wall.data.materials)
            wall.data.materials.append(facade_mat)
            exposed = caps | {face}
            for polygon in wall.data.polygons:
                if any(polygon.normal[axis] * sign > .9 for axis, sign in exposed):
                    polygon.material_index = slot
        # Viewer normals are Y-up with -Z as canonical Y. Assign only the
        # selected face; a shared partition must keep its opposite finish.
        for face_key, finish in wall_data.get("material_overrides", {}).items():
            normal = finish.get("normal", {}) if isinstance(finish, dict) else {}
            if not all(axis in normal for axis in ("x", "y", "z")):
                continue
            from mathutils import Vector
            desired = Vector((float(normal["x"]), -float(normal["z"]), float(normal["y"])))
            if desired.length < 0.01:
                continue
            desired.normalize()
            name = f"mat_wall_{wall_id}_{face_key}"
            face_material = catalog_texture_material(f"{name}_catalog", finish) or _wall_material_from_config(finish, name)
            if not face_material:
                continue
            slot = len(wall.data.materials)
            wall.data.materials.append(face_material)
            normal_matrix = wall.matrix_world.to_3x3().inverted().transposed()
            for polygon in wall.data.polygons:
                world_normal = (normal_matrix @ polygon.normal).normalized()
                wraps_corner = (
                    exterior_face and face_key == wall.get("archgen_wall_exterior_face")
                    and any(world_normal[axis] * sign > .9 for axis, sign in caps)
                )
                if world_normal.dot(desired) > 0.75 or wraps_corner:
                    polygon.material_index = slot
        result.append(wall)
    return result


def _build_balcony_rail(center, horizontal, length, base_z, height, *, material=None):
    """A horizontal handrail and evenly spaced balusters with clear sightlines."""
    objects = []
    count = max(2, math.ceil(length/.135)+1)
    pieces = [(0, height-.045, length, .09, .09)]
    pieces.extend((
        (length-.035) * (i/(count-1)-.5), height/2, .035, .045, height,
    ) for i in range(count))
    for along, z, span, depth, h in pieces:
        x, y = center
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x+along if horizontal else x, y if horizontal else y+along, base_z+z))
        obj = bpy.context.active_object
        obj.scale = (span, depth, h) if horizontal else (depth, span, h)
        objects.append(obj)
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.join()
    rail = objects[0]
    metal = material or create_pbr_material("mat_balcony_rail", "solid", [.24, .23, .22], metalness=.65)
    if metal:
        rail.data.materials.append(metal)
    return rail


def build_stair_opening_guards(openings):
    """Guard approved slab edges while leaving the stair exit open."""
    for opening in openings:
        for index, edge in enumerate(opening.get("guard_edges", [])):
            a, b = edge["start"], edge["end"]
            center = (a["x"]+b["x"])/2, (a["y"]+b["y"])/2
            rail = _build_balcony_rail(center, a["y"] == b["y"],
                                       math.hypot(b["x"]-a["x"], b["y"]-a["y"]),
                                       opening["position"]["z"], 1.10,
                                       material=charcoal_stair_rail_material() if opening.get("finish") == "timber_charcoal" else None)
            rail.name = f"StairOpeningGuard_{opening['id']}_{index}"
            rail["archgen_floor_level"] = opening["floor_level"]
            rail["archgen_stair_guard_for"] = opening["id"]


# ─── Walls with Baseboards & Dollhouse Caps ────────────────────────────────────

def build_walls(
    rooms: List[Dict[str, Any]],
    wall_height: float = 2.8,
    wall_thickness: float = 0.20,
    add_baseboards: bool = False,
    default_wall_config: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Any], List[Dict[str, Any]]]:
    """
    Constructs clean perimeter and partition walls for all rooms.
    Eliminates corner overlap to prevent Z-fighting and blinking.
    Automatically generates interior doorways between adjacent rooms so the home is connected.
    """
    if bpy is None or not rooms:
        return [], []

    wall_objects = []
    auto_doors = []
    house_wall_cfg = _select_house_wall_config(rooms, default_wall_config)
    wall_mat = _wall_material_from_config(house_wall_cfg, "mat_house_wall_shared")

    # Collect proposed wall segments with non-overlapping corners
    raw_wall_segments = []
    for room in rooms:
        bounds = room.get("bounds", {})
        rx, ry = bounds.get("x", 0.0), bounds.get("y", 0.0)
        rw, rd = bounds.get("width", 4.0), bounds.get("depth", 4.0)
        room_id = room.get("id", "room")

        # North & South run full width rw
        # East & West run strictly BETWEEN North & South to eliminate corner overlap and blinking
        inner_d = max(rd - (2.0 * wall_thickness), 0.20)
        segments = [
            # South wall (y min)
            (rx + rw / 2.0, ry + wall_thickness / 2.0, rw, wall_thickness, 0, room_id, rx, ry, rw, rd),
            # North wall (y max)
            (rx + rw / 2.0, ry + rd - wall_thickness / 2.0, rw, wall_thickness, 1, room_id, rx, ry, rw, rd),
            # West wall (x min)
            (rx + wall_thickness / 2.0, ry + rd / 2.0, wall_thickness, inner_d, 2, room_id, rx, ry, rw, rd),
            # East wall (x max)
            (rx + rw - wall_thickness / 2.0, ry + rd / 2.0, wall_thickness, inner_d, 3, room_id, rx, ry, rw, rd),
        ]
        raw_wall_segments.extend(segments)

    # Deduplicate shared partition walls between adjacent rooms & record connecting doorways
    deduped_segments = []
    connected_pairs = set()

    for seg in raw_wall_segments:
        wx, wy, sx, sy, sidx, room_id, rx, ry, rw, rd = seg
        is_duplicate = False

        for existing in deduped_segments:
            ex, ey, esx, esy, _, e_room_id, erx, ery, erw, erd = existing
            is_same_orientation = (sx > sy and esx > esy) or (sx <= sy and esx <= esy)
            if is_same_orientation:
                dist = math.hypot(wx - ex, wy - ey)
                if dist < wall_thickness * 1.5:
                    is_duplicate = True
                    pair_key = tuple(sorted([room_id, e_room_id]))
                    if pair_key not in connected_pairs and room_id != e_room_id:
                        connected_pairs.add(pair_key)
                        # Add an automatic architectural doorway between the two touching rooms
                        mid_x = round((wx + ex) / 2.0, 2)
                        mid_y = round((wy + ey) / 2.0, 2)
                        is_vert = (sx <= sy)
                        auto_doors.append({
                            "id": f"door_auto_{room_id}_{e_room_id}",
                            "type": "interior_door",
                            "position": [mid_x, mid_y, 0.0],
                            "width": 1.0,
                            "height": 2.1,
                            "wall": "left" if is_vert else "front",
                        })
                    break

        if not is_duplicate:
            deduped_segments.append(seg)

    # Construct clean single partition walls with proper elevations and UV tiling
    for seg in deduped_segments:
        wx, wy, sx, sy, sidx, room_id, rx, ry, rw, rd = seg
        # Wall base sits right on top of floor slab at +0.01
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(wx, wy, 0.01 + wall_height / 2.0))
        wall = bpy.context.active_object
        wall.name = f"wall_{room_id}_{sidx}"
        wall.scale = (sx, sy, wall_height)
        wall["archgen_wall_vertical"] = sx <= sy
        wall["archgen_wall_length"] = sy if sx <= sy else sx
        wall["archgen_wall_thickness"] = sx if sx <= sy else sy
        wall["archgen_wall_height"] = wall_height
        wall["archgen_wall_base_z"] = 0.01

        if wall_mat:
            wall.data.materials.append(wall_mat)

        apply_box_uv_mapping(wall, tile_meters=1.8)
        wall_objects.append(wall)

    return wall_objects, auto_doors


