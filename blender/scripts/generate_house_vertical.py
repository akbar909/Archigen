"""Lighting, stairs, roof, and exterior site features."""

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

from generate_house_materials import apply_box_uv_mapping, apply_ceiling_finish, charcoal_stair_rail_material, create_pbr_material
from generate_house_opening_models import _try_import_gate_model

def setup_lighting():
    """Adds balanced warm sunlight and soft fill lights without overexposure."""
    if bpy is None:
        return

    # Warm directional sun at 45 degree angle
    bpy.ops.object.light_add(type='SUN', location=(14, -14, 20))
    sun = bpy.context.active_object
    sun.name = "ArchGen_WarmSun"
    sun.data.energy = 1.6
    sun.data.color = (1.0, 0.98, 0.94)  # Warm white sunlight
    sun.rotation_euler = (math.radians(45), math.radians(20), math.radians(45))

    # Soft ambient fill light
    bpy.ops.object.light_add(type='SUN', location=(-12, 12, 16))
    fill = bpy.context.active_object
    fill.name = "ArchGen_SoftFill"
    fill.data.energy = 0.5
    fill.data.color = (0.85, 0.92, 1.0)  # Cool sky reflection
    fill.rotation_euler = (math.radians(-35), math.radians(-15), math.radians(225))


# ─── Multi-Floor Staircases, Intermediate Slabs, Roof & Site ──────────────────

def build_staircase(stair_def: Dict[str, Any], lower_elevation: float = 0.0, upper_elevation: float = 3.0,
                    upper_opening: Dict[str, Any] | None = None) -> List[Any]:
    """Build the selected flight geometry inside its reserved vertical core."""
    if bpy is None or not stair_def:
        return []
    if stair_def.get("run_axis") == "x":
        # Build in the existing flight coordinate system, then rotate every
        # component together into its canonical world-space bounding box.
        position, dimensions = stair_def["position"], stair_def["dimensions"]
        local = {**stair_def, "run_axis": "y", "position": {"x": 0, "y": 0},
                 "dimensions": {**dimensions, "width": dimensions["depth"], "depth": dimensions["width"]}}
        local_opening = None
        if upper_opening:
            opening_pos, opening_dim = upper_opening["position"], upper_opening["dimensions"]
            local_opening = {
                "position": {"x": opening_pos["y"]-position["y"],
                             "y": position["x"]+dimensions["width"]-opening_pos["x"]-opening_dim["width"]},
                "dimensions": {"width": opening_dim["depth"], "depth": opening_dim["width"]},
            }
        objects = build_staircase(local, lower_elevation, upper_elevation, local_opening)
        for obj in objects:
            x, y, z = obj.location
            obj.location = (position["x"] + dimensions["width"] - y, position["y"] + x, z)
            obj.rotation_euler[2] += math.pi / 2
        return objects
    pos = stair_def.get("position", {})
    dim = stair_def.get("dimensions", {})
    sx = float(pos.get("x", 0.0))
    sy = float(pos.get("y", 0.0))
    sw = float(dim.get("width", 2.2))
    sd = float(dim.get("depth", 3.4))
    sh = upper_elevation - lower_elevation
    default_steps = max(16, math.ceil(sh / .175 / 2 - 1e-9) * 2)
    steps_count = max(16, int(stair_def.get("steps", stair_def.get("risers", default_steps))))
    if steps_count % 2:
        steps_count += 1
    steps_per_flight = steps_count // 2
    riser_h = sh / steps_count
    stair_type = str(stair_def.get("type") or stair_def.get("configuration") or "u_shaped")
    central_gap = 0.16
    flight_w = (sw - central_gap) / 2.0
    default_clear = flight_w if stair_type == "u_shaped" else min(sw, 1.1)
    clear_w = float(stair_def.get("clear_width", default_clear))
    # Keep the declared landing depth. Silently clamping it changed the tread
    # run after preflight and made the 3D stair disagree with the CAD plan.
    landing_d = float(stair_def.get("landing_depth", max(.9, clear_w)))
    run_d = sd - landing_d
    tread_d = run_d / steps_per_flight
    lower_level = int(stair_def.get("floor_level", round(lower_elevation / max(sh, 0.1))))
    upper_level = lower_level + 1
    name_prefix = f"Stair_L{lower_level}_L{upper_level}"

    curated_finish = stair_def.get("finish") == "timber_charcoal"
    wood_mat = create_pbr_material("mat_stair_tread", "wood")
    metal_mat = charcoal_stair_rail_material() if curated_finish else create_pbr_material("mat_stair_railing", "metal")
    created = []

    def tag(obj, component):
        obj["archgen_floor_level"] = lower_level
        obj["archgen_upper_floor_level"] = upper_level
        obj["archgen_stair_id"] = str(stair_def.get("id", name_prefix))
        obj["archgen_stair_component"] = component

    def add_tread(name, x, y, z, width, depth, component="tread"):
        thickness = min(0.16, riser_h * 0.85)
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, y, z-thickness/2))
        obj = bpy.context.active_object
        obj.name = name
        obj.scale = (width, depth, thickness)
        tag(obj, component)
        if wood_mat:
            obj.data.materials.append(wood_mat)
        if curated_finish:
            apply_box_uv_mapping(obj, tile_meters=1.5)
        created.append(obj)

    def add_rail_post(name, x, y, base, top):
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(x, y, (base+top)/2))
        obj = bpy.context.active_object
        obj.name = name
        obj.scale = (.035, .035, top-base)
        tag(obj, "rail_post")
        if metal_mat:
            obj.data.materials.append(metal_mat)
        created.append(obj)

    if upper_opening:
        opening_pos, opening_dim = upper_opening["position"], upper_opening["dimensions"]
        extension_name = f"{name_prefix}_ExitThreshold"
        if stair_type == "straight":
            gap = opening_pos["y"]+opening_dim["depth"]-sy-sd
            if gap > .001:
                add_tread(extension_name, sx+sw/2, sy+sd+gap/2, upper_elevation, sw, gap, "threshold")
        elif stair_type == "l_shaped":
            gap = opening_pos["x"]+opening_dim["width"]-sx-sw
            if gap > .001:
                add_tread(extension_name, sx+sw+gap/2, sy+sd-clear_w/2, upper_elevation, gap, clear_w, "threshold")
        else:
            gap = sy-opening_pos["y"]
            if gap > .001:
                exit_x = sx + (flight_w/2 if stair_def.get("start_side") == "right" else sw-flight_w/2)
                add_tread(extension_name, exit_x, sy-gap/2, upper_elevation, flight_w, gap, "threshold")

    if stair_type in ("straight", "l_shaped"):

        def rail_between(name, start, end):
            a, b = mathutils.Vector(start), mathutils.Vector(end)
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(a + b) / 2.0)
            rail = bpy.context.active_object
            rail.name = name
            rail.scale = (0.045, 0.045, (b - a).length)
            rail.rotation_euler = (b - a).to_track_quat('Z', 'Y').to_euler()
            tag(rail, "handrail")
            if metal_mat:
                rail.data.materials.append(metal_mat)
            created.append(rail)

        if stair_type == "straight":
            straight_landing = landing_d
            straight_run = sd - straight_landing
            tread = straight_run / steps_count
            for index in range(steps_count):
                add_tread(f"{name_prefix}_Straight_{index + 1:02d}", sx + sw / 2.0,
                          sy + (index + .5) * tread, lower_elevation + (index + 1) * riser_h,
                          sw, tread + .025)
            add_tread(f"{name_prefix}_StraightLanding", sx + sw / 2, sy + straight_run + straight_landing / 2,
                      upper_elevation, sw, straight_landing, component="landing")
            for x in (sx + .04, sx + sw - .04):
                rail_between(f"{name_prefix}_StraightRail", (x, sy, lower_elevation + .9),
                             (x, sy + straight_run, upper_elevation + .9))
                for index in range(steps_count):
                    base = lower_elevation + (index+1)*riser_h
                    add_rail_post(f"{name_prefix}_StraightPost", x, sy+(index+.5)*tread, base, base+.9-riser_h/2)
        else:
            # Northbound lower flight, square landing, eastbound upper flight.
            run_y, run_x = sd - landing_d, sw - landing_d
            tread_y, tread_x = run_y / steps_per_flight, run_x / steps_per_flight
            for index in range(steps_per_flight):
                add_tread(f"{name_prefix}_L_Lower_{index + 1:02d}", sx + clear_w / 2,
                          sy + (index + .5) * tread_y, lower_elevation + (index + 1) * riser_h,
                          clear_w, tread_y + .025)
                add_tread(f"{name_prefix}_L_Upper_{index + 1:02d}", sx + landing_d + (index + .5) * tread_x,
                          sy + sd - clear_w / 2, lower_elevation + (steps_per_flight + index + 1) * riser_h,
                          tread_x + .025, clear_w)
            add_tread(f"{name_prefix}_L_Landing", sx + landing_d / 2, sy + sd - landing_d / 2,
                      lower_elevation + sh / 2, landing_d, landing_d, component="landing")
            for offset in (.04, clear_w - .04):
                rail_between(f"{name_prefix}_L_LowerRail", (sx + offset, sy, lower_elevation + .9),
                             (sx + offset, sy + run_y, lower_elevation + sh / 2 + .9))
                rail_between(f"{name_prefix}_L_UpperRail", (sx + landing_d, sy + sd - offset, lower_elevation + sh / 2 + .9),
                             (sx + sw, sy + sd - offset, upper_elevation + .9))
                for index in range(steps_per_flight):
                    base = lower_elevation + (index+1)*riser_h
                    add_rail_post(f"{name_prefix}_L_LowerPost", sx+offset, sy+(index+.5)*tread_y,
                                  base, base+.9-riser_h/2)
                    base += sh/2
                    add_rail_post(f"{name_prefix}_L_UpperPost", sx+landing_d+(index+.5)*tread_x, sy+sd-offset,
                                  base, base+.9-riser_h/2)
        return created

    # Mirror the two U flights together so the lower flight starts by the
    # selected wall. The landing and slab opening keep the same footprint.
    def flight_x(offset):
        return sx + (sw - offset if stair_def.get("start_side") == "right" else offset)

    for index in range(steps_per_flight):
        tread_z = lower_elevation + (index + 1) * riser_h
        tread_y = sy + (index + 0.5) * tread_d
        add_tread(
            f"{name_prefix}_LowerTread_{index + 1:02d}",
            flight_x(flight_w / 2.0), tread_y, tread_z,
            flight_w, tread_d + 0.025,
        )

    landing_z = lower_elevation + sh / 2.0
    bpy.ops.mesh.primitive_cube_add(
        size=1.0,
        location=(sx + sw / 2.0, sy + run_d + landing_d / 2.0, landing_z-.09),
    )
    landing = bpy.context.active_object
    landing.name = f"{name_prefix}_Landing"
    landing.scale = (sw, landing_d, 0.18)
    tag(landing, "landing")
    if wood_mat:
        landing.data.materials.append(wood_mat)
    created.append(landing)

    for index in range(steps_per_flight):
        tread_z = landing_z + (index + 1) * riser_h
        tread_y = sy + run_d - (index + 0.5) * tread_d
        add_tread(
            f"{name_prefix}_UpperTread_{index + 1:02d}",
            flight_x(sw - flight_w / 2.0),
            tread_y, tread_z, flight_w, tread_d + 0.025,
        )

    def add_sloped_rail(name, x, y0, y1, z0, z1):
        length_plan = abs(y1 - y0)
        length = math.hypot(length_plan, z1 - z0)
        bpy.ops.mesh.primitive_cube_add(
            size=1.0,
            location=(x, (y0 + y1) / 2.0, (z0 + z1) / 2.0),
        )
        rail = bpy.context.active_object
        rail.name = name
        rail.scale = (0.045, length, 0.045)
        rail.rotation_euler[0] = math.atan2(z1 - z0, y1 - y0)
        tag(rail, "handrail")
        if metal_mat:
            rail.data.materials.append(metal_mat)
        created.append(rail)

    rail_h = 0.90
    add_sloped_rail(
        f"{name_prefix}_LowerHandrail", flight_x(0.04),
        sy, sy + run_d,
        lower_elevation + rail_h, landing_z + rail_h,
    )
    add_sloped_rail(
        f"{name_prefix}_UpperHandrail", flight_x(sw - 0.04),
        sy + run_d, sy,
        landing_z + rail_h, upper_elevation + rail_h,
    )
    # Support the free side of both flights and the rails seen in the exported
    # model. The post bases sit on the actual tread surfaces.
    for index in range(steps_per_flight):
        offset = (index+.5)*tread_d
        base = lower_elevation + (index+1)*riser_h
        add_rail_post(f"{name_prefix}_LowerPost", flight_x(.04), sy+offset, base, base+rail_h-riser_h/2)
        base += sh/2
        add_rail_post(f"{name_prefix}_UpperPost", flight_x(sw-.04), sy+run_d-offset, base, base+rail_h-riser_h/2)

    # Landing guard at the turning edge closes the fall hazard between flights.
    bpy.ops.mesh.primitive_cube_add(
        size=1.0,
        location=(sx + sw / 2.0, sy + sd - 0.04, landing_z + rail_h),
    )
    landing_rail = bpy.context.active_object
    landing_rail.name = f"{name_prefix}_LandingGuard"
    landing_rail.scale = (sw, 0.045, 0.045)
    tag(landing_rail, "guardrail")
    if metal_mat:
        landing_rail.data.materials.append(metal_mat)
    created.append(landing_rail)
    for index in range(math.ceil(sw/.12)+1):
        x = sx + .04 + (sw-.08)*index/math.ceil(sw/.12)
        add_rail_post(f"{name_prefix}_LandingPost", x, sy+sd-.04, landing_z, landing_z+rail_h)

    return created


def build_intermediate_slab(
    rooms: List[Dict[str, Any]],
    stair_def: Optional[Dict[str, Any]] = None,
    elevation: float = 3.0,
    slab_thickness: float = 0.22
) -> List[Any]:
    """Constructs upper floor slab with precise boolean cutout for staircase."""
    if bpy is None or not rooms:
        return []
    min_x = min(float(r.get("bounds", {}).get("x", 0)) for r in rooms)
    max_x = max(float(r.get("bounds", {}).get("x", 0)) + float(r.get("bounds", {}).get("width", 4)) for r in rooms)
    min_y = min(float(r.get("bounds", {}).get("y", 0)) for r in rooms)
    max_y = max(float(r.get("bounds", {}).get("y", 0)) + float(r.get("bounds", {}).get("depth", 4)) for r in rooms)
    w = max_x - min_x
    d = max_y - min_y
    cx = (min_x + max_x) / 2.0
    cy = (min_y + max_y) / 2.0
    cz = elevation - slab_thickness / 2.0

    wood_mat = create_pbr_material("mat_intermediate_slab", "wood")
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
    slab = bpy.context.active_object
    slab.name = f"intermediate_slab_{int(elevation)}"
    slab.scale = (max(0.1, w - 0.04), max(0.1, d - 0.04), slab_thickness)
    if wood_mat:
        slab.data.materials.append(wood_mat)

    # Boolean cutout for staircase
    if stair_def:
        spos = stair_def.get("position", {})
        sdim = stair_def.get("dimensions", {})
        stx = float(spos.get("x", 0)) + float(sdim.get("width", 1.1)) / 2.0
        sty = float(spos.get("y", 0)) + float(sdim.get("depth", 2.8)) / 2.0
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(stx, sty, cz))
        cutter = bpy.context.active_object
        cutter.name = "_stair_opening_cutter"
        cutter.scale = (float(sdim.get("width", 1.1)) + 0.1, float(sdim.get("depth", 2.8)) + 0.1, slab_thickness * 2.0)
        mod = slab.modifiers.new(name="StairOpening", type='BOOLEAN')
        mod.operation = 'DIFFERENCE'
        mod.object = cutter
        mod.solver = 'FAST'
        cutter.hide_render = True
        cutter.display_type = 'WIRE'

    return [slab]


def build_roof_structure(
    bldg_w: float,
    bldg_d: float,
    cx: float,
    cy: float,
    top_elevation: float,
    roof_data: Dict[str, Any]
) -> List[Any]:
    """Procedurally builds roof structure matching building footprint with dedicated naming."""
    if bpy is None:
        return []
    roof_type = str(roof_data.get("type", "parapet")).lower()
    slab_mat = create_pbr_material("mat_roof_slab", "concrete")
    trim_mat = create_pbr_material("mat_roof_trim", "trim")
    created = []

    # Main horizontal roof ceiling slab
    slab_thickness = 0.20
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, top_elevation + slab_thickness / 2.0))
    roof_slab = bpy.context.active_object
    roof_slab.name = "Roof_Main_Structure"
    roof_slab.scale = (bldg_w + 0.4, bldg_d + 0.4, slab_thickness)
    if slab_mat:
        roof_slab.data.materials.append(slab_mat)
    apply_box_uv_mapping(roof_slab, tile_meters=1.5)
    created.append(roof_slab)

    if roof_type in ["parapet", "flat"]:
        # Parapet perimeter wall around the roof deck
        parapet_h = 0.90
        parapet_t = 0.18
        walls_cfg = [
            (cx, cy - bldg_d / 2.0, bldg_w + 0.4, parapet_t),
            (cx, cy + bldg_d / 2.0, bldg_w + 0.4, parapet_t),
            (cx - bldg_w / 2.0, cy, parapet_t, bldg_d + 0.4),
            (cx + bldg_w / 2.0, cy, parapet_t, bldg_d + 0.4),
        ]
        for i, (px, py, pw, pd) in enumerate(walls_cfg):
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(px, py, top_elevation + slab_thickness + parapet_h / 2.0))
            pwall = bpy.context.active_object
            pwall.name = f"Roof_Parapet_Wall_{i+1}"
            pwall.scale = (pw, pd, parapet_h)
            if trim_mat:
                pwall.data.materials.append(trim_mat)
            # Keep parapets in world space. A child of the non-uniformly scaled
            # slab exported with the slab transform a second time in glTF,
            # producing the huge floating rectangle that followed Roof ON/OFF.
            apply_box_uv_mapping(pwall, tile_meters=1.5)
            created.append(pwall)
    elif roof_type == "gable":
        gable_h = 1.80
        bpy.ops.mesh.primitive_cone_add(
            vertices=4,
            radius1=(bldg_w + 0.8) / 1.414,
            depth=gable_h,
            location=(cx, cy, top_elevation + slab_thickness + gable_h / 2.0)
        )
        gable = bpy.context.active_object
        gable.name = "Roof_Gable_Structure"
        gable.rotation_euler = (0, 0, math.radians(45))
        if trim_mat:
            gable.data.materials.append(trim_mat)
        apply_box_uv_mapping(gable, tile_meters=1.5)
        created.append(gable)

    return created


def build_architectural_envelope(architecture, walls=()):
    """Build roofs and facade relief directly from canonical envelope dimensions."""
    if bpy is None:
        return
    supports = architecture.get("projection_supports", [])
    if supports:
        concrete = create_pbr_material("mat_projection_support", "solid", [.48, .45, .41], roughness=.82)
        for index, support in enumerate(supports):
            p, d = support["position"], support["dimensions"]
            obj = _envelope_box(f"Projection_{support['kind']}_{index}", (p["x"], p["y"], p["z"]),
                                (d["width"], d["depth"], d["height"]), concrete)
            obj["archgen_projection_support"] = index
            obj["archgen_floor_level"] = support["level"]
    decks = []
    for index, section in enumerate(architecture.get("roof_sections", [])):
        p, d = section["position"], section["dimensions"]
        overhang = section["overhang"]
        x0, y0, z = p["x"]-overhang, p["y"]-overhang, p["z"]
        w, depth = d["width"]+2*overhang, d["depth"]+2*overhang
        roof_type = section["type"]
        name = f"Roof_{section['level']}_{index}"
        material = section["material"]
        concrete = create_pbr_material("mat_roof_concrete", "concrete")
        covering = create_pbr_material(
            f"mat_roof_{material}", "solid", [.53, .22, .12] if material == "terracotta" else [.21, .23, .25],
            roughness=.8,
        )
        thickness = d["height"] if roof_type == "flat" else .19
        slab = _envelope_box(name+"_Deck", (x0, y0, z), (w, depth, thickness), concrete)
        apply_ceiling_finish(slab, architecture.get("ceiling_color"))
        slab["archgen_roof_section"] = index
        slab["archgen_floor_level"] = section["level"]
        decks.append(slab)
        if roof_type == "parapet":
            peers = []
            for other in architecture["roof_sections"]:
                if other is section or other["level"] != section["level"]:
                    continue
                op, od = other["position"], other["dimensions"]
                peers.append((op["x"], op["y"], op["x"]+od["width"], op["y"]+od["depth"]))
            for j, strip in enumerate(_parapet_edges((x0, y0, x0+w, y0+depth), peers)):
                px, py, sx, sy = strip
                part = _envelope_box(f"{name}_Parapet_{j}", (px, py, z+thickness),
                                     (sx, sy, d["height"]), covering)
                part["archgen_floor_level"] = section["level"]
        elif roof_type in {"gable", "hip", "shed"}:
            pitch = _pitched_roof(name, roof_type, x0, y0, z+thickness, w, depth, d["height"],
                                  covering, section.get("pitch_bounds"))
            pitch["archgen_roof_pitch"] = index
            pitch["archgen_floor_level"] = section["level"]

    trim_walls_at_roof_decks(walls, decks)
    facade = architecture.get("facade", {})
    if facade:
        trim = create_pbr_material("mat_facade_trim", facade["material"], facade.get("trim", [.33, .28, .22]))
        for index, detail in enumerate(facade.get("details", [])):
            p, d = detail["position"], detail["dimensions"]
            obj = _envelope_box(f"Facade_{detail['kind']}_{index}", (p["x"],p["y"],p["z"]),
                                (d["width"],d["depth"],d["height"]), trim)
            obj["archgen_facade_detail"] = index
            obj["archgen_floor_level"] = detail["level"]


def trim_walls_at_roof_decks(walls, decks):
    """Give the deck sole ownership of the wall volume it occupies."""
    bpy.context.view_layer.update()

    def bounds(obj):
        points = [obj.matrix_world @ mathutils.Vector(vertex) for vertex in obj.bound_box]
        return [(min(p[i] for p in points), max(p[i] for p in points)) for i in range(3)]

    deck_bounds = [(deck, bounds(deck)) for deck in decks]
    cutters = {}
    for wall in walls:
        if wall.get("archgen_balcony_guard"):
            continue
        wall_bounds = bounds(wall)
        for deck, box in deck_bounds:
            if deck.get("archgen_floor_level") != wall.get("archgen_floor_level"):
                continue
            if all(min(b, d) - max(a, c) > .0005 for (a, b), (c, d) in zip(wall_bounds, box)):
                cutter = cutters.get(deck.name)
                if cutter is None:
                    # Pad the horizontal sides so a flush wall face is fully
                    # inside the cutter even after coordinate rounding.
                    bpy.ops.mesh.primitive_cube_add(size=1, location=tuple((a+b)/2 for a, b in box))
                    cutter = bpy.context.active_object
                    cutter.name = f"_RoofDeckCutter_{deck.name}"
                    cutter.scale = tuple(b-a+(.002 if axis < 2 else 0) for axis, (a, b) in enumerate(box))
                    cutter.hide_render = True
                    cutters[deck.name] = cutter
                cut = wall.modifiers.new(name=f"RoofDeck_{deck.name}", type='BOOLEAN')
                cut.operation = 'DIFFERENCE'
                cut.object = cutter
                cut.solver = 'EXACT'


def _envelope_box(name, origin, size, material):
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=tuple(a+b/2 for a, b in zip(origin, size)))
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = size
    if material:
        obj.data.materials.append(material)
    apply_box_uv_mapping(obj, tile_meters=1.5)
    return obj


def _parapet_edges(rect, peers):
    """Return only the free perimeter, omitting internal roof panel seams."""
    for axis in (1, 0):
        along = 1-axis
        start, end = rect[along], rect[along+2]
        width = min(.13, (rect[axis+2]-rect[axis])/2)
        for edge, opposite, inset in ((rect[axis], axis+2, 0), (rect[axis+2], axis, width)):
            covered = [(max(start, p[along]), min(end, p[along+2])) for p in peers
                       if abs(edge-p[opposite]) < .001 and p[along] < end and p[along+2] > start]
            points = sorted({start, end, *(value for pair in covered for value in pair)})
            for left, right in zip(points, points[1:]):
                if right-left < .01 or any(lo <= (left+right)/2 <= hi for lo, hi in covered):
                    continue
                if axis == 0:
                    # Horizontal runs own the corner when they are present.
                    if abs(left-start) < .001 and not any(abs(p[3]-start) < .001 and p[0] < edge+.001 < p[2]+.001 for p in peers):
                        left += min(.13, (end-start)/2)
                    if abs(right-end) < .001 and not any(abs(p[1]-end) < .001 and p[0] < edge+.001 < p[2]+.001 for p in peers):
                        right -= min(.13, (end-start)/2)
                if right-left >= .01:
                    yield (left, edge-inset, right-left, width) if axis == 1 else (edge-inset, left, width, right-left)


def _pitched_roof(name, kind, x, y, z, width, depth, height, material, pitch_bounds=None):
    import bmesh

    left, bottom, right, top = pitch_bounds or (x, y, x+width, y+depth)
    swapped = top-bottom > right-left
    run, span = (top-bottom, right-left) if swapped else (right-left, top-bottom)
    # One height function across every panel in a compound footprint. Each
    # plane owns the region where it is the lowest plane of the roof.
    if kind == "shed":
        planes = [(0, height/span, 0)]
    else:
        planes = [(0, 2*height/span, 0), (0, -2*height/span, 2*height)]
        if kind == "hip":
            end = min(span*.45, run*.42)
            planes += [(height/end, 0, 0), (-height/end, 0, height*run/end)]

    def value(plane, point):
        return plane[0]*point[0] + plane[1]*point[1] + plane[2]

    def clip(polygon, face, other):
        result = []
        for a, b in zip(polygon, polygon[1:] + polygon[:1]):
            first, last = value(face, a)-value(other, a), value(face, b)-value(other, b)
            if first <= 0:
                result.append(a)
            if (first < 0 < last) or (last < 0 < first):
                t = first / (first-last)
                result.append(tuple(p + (q-p)*t for p, q in zip(a, b)))
        return result

    a, b = (y-bottom, x-left) if swapped else (x-left, y-bottom)
    du, dv = (depth, width) if swapped else (width, depth)
    border = [(a, b), (a+du, b), (a+du, b+dv), (a, b+dv)]
    points, faces, indices = [], [], {}

    def add_face(vertices):
        face = []
        for u, v, h in vertices:
            px, py = (left+v-x, bottom+u-y) if swapped else (left+u-x, bottom+v-y)
            key = tuple(round(coord, 6) for coord in (px, py, max(0., h)))
            if key not in indices:
                indices[key] = len(points)
                points.append(key)
            if indices[key] not in face:
                face.append(indices[key])
        if len(face) >= 3:
            faces.append(face)

    underside, sides = [], []
    for plane in planes:
        polygon = border
        for other in planes:
            if plane != other:
                polygon = clip(polygon, plane, other)
        profile = [(u, v, value(plane, (u, v))) for u, v in polygon]
        add_face(profile)
        for p, q in zip(profile, profile[1:] + profile[:1]):
            if any(abs(p[axis]-edge) < 1e-6 and abs(q[axis]-edge) < 1e-6
                   for axis, edge in ((0, a), (0, a+du), (1, b), (1, b+dv))):
                if p[:2] != q[:2]:
                    sides.append((p, q))
    # Close each clipped panel with the same edge subdivisions as its surface.
    for axis, edge, reverse in ((1, b, False), (0, a+du, False), (1, b+dv, True), (0, a, True)):
        edge_points = {p[:2] for segment in sides for p in segment if abs(p[axis]-edge) < 1e-6}
        underside.extend((*p, 0) for p in sorted(edge_points, reverse=reverse))
    add_face(underside)
    for p, q in sides:
        add_face([p, q, (*q[:2], 0), (*p[:2], 0)])
    mesh = bpy.data.meshes.new(name+"_Mesh")
    mesh.from_pydata(points, [], faces)
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name+"_"+kind.title(), mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = (x, y, z)
    if material:
        obj.data.materials.append(material)
    apply_box_uv_mapping(obj, tile_meters=1.5)
    return obj


def clip_path_start_after_driveway(
    start_x: float, start_y: float, end_x: float, end_y: float,
    drive_x0: float, drive_y0: float, drive_width: float, drive_depth: float,
) -> tuple[float, float] | None:
    """Remove the portion already covered by the driveway to prevent coplanar overlap."""
    x1, y1 = drive_x0 + drive_width, drive_y0 + drive_depth
    if not (drive_x0 <= start_x <= x1 and drive_y0 <= start_y <= y1):
        return start_x, start_y
    if drive_x0 <= end_x <= x1 and drive_y0 <= end_y <= y1:
        return None
    dx, dy = end_x - start_x, end_y - start_y
    exits = []
    if dx > 1e-6:
        exits.append((x1 - start_x) / dx)
    elif dx < -1e-6:
        exits.append((drive_x0 - start_x) / dx)
    if dy > 1e-6:
        exits.append((y1 - start_y) / dy)
    elif dy < -1e-6:
        exits.append((drive_y0 - start_y) / dy)
    valid = [amount for amount in exits if 0.0 <= amount <= 1.0]
    if not valid:
        return start_x, start_y
    amount = min(valid)
    # Two centimetres of overlap avoids a hairline gap without creating a broad
    # coplanar region that flickers or appears cut away near the gate.
    overlap = min(0.02 / max(math.hypot(dx, dy), 1e-6), amount)
    amount -= overlap
    return start_x + dx * amount, start_y + dy * amount


def build_exterior_features(
    site_data: Dict[str, Any],
    exterior_data: Dict[str, Any],
    bldg_w: float,
    bldg_d: float,
    cx: float,
    cy: float
) -> List[Any]:
    """Constructs boundary walls, entrance gate, driveway, and landscaping."""
    if bpy is None:
        return []
    plot = site_data.get("plot", {})
    pw = float(plot.get("width", bldg_w + 6.0))
    pd = float(plot.get("depth", bldg_d + 8.0))
    sb = site_data.get("setbacks", {})
    sb_f = float(sb.get("front", 3.5))

    wall_mat = create_pbr_material("mat_boundary_wall", exterior_data.get("boundary_wall", {}).get("material", "concrete"))
    gate_mat = create_pbr_material("mat_entrance_gate", "metal")
    drive_mat = create_pbr_material("mat_driveway_paving", "concrete")
    created = []

    boundary = exterior_data.get("boundary_wall", {})
    gate_cfg = exterior_data.get("gate", {})
    drive_cfg = exterior_data.get("driveway", {})
    if drive_cfg.get("enabled") is False:
        drive_cfg = {}
    entrance_path_cfg = exterior_data.get("entrance_path", {})
    bw_h = float(boundary.get("height", 1.8))
    bw_t = float(boundary.get("thickness", 0.15))
    plot_cx, plot_cy = pw / 2.0, pd / 2.0
    drive_w = min(pw, max(0.0, float(drive_cfg.get("width", 3.8))))
    drive_d = min(pd, max(0.0, float(drive_cfg.get("depth", sb_f))))
    drive_pos = drive_cfg.get("position", {})
    drive_x0 = max(0.0, min(pw - drive_w, float(drive_pos.get("x", plot_cx - drive_w / 2.0))))
    drive_y0 = max(0.0, min(pd - drive_d, float(drive_pos.get("y", 0.0))))
    gate_side = gate_cfg.get("side", site_data.get("road", {}).get("side", "south"))
    vertical_gate = gate_cfg.get("axis") == "y" or gate_side in {"east", "west"}
    gate_w = min(float(gate_cfg.get("width", drive_d if vertical_gate else drive_w)), pd if vertical_gate else pw)
    gate_h = float(gate_cfg.get("height", bw_h))
    gate_pos = gate_cfg.get("position", {})
    gate_x = float(gate_pos.get("x", pw if gate_side == "east" else 0.0 if vertical_gate else drive_x0)) + (0 if vertical_gate else gate_w / 2)
    gate_y = float(gate_pos.get("y", pd if gate_side == "north" else drive_y0 if vertical_gate else 0.0)) + (gate_w / 2 if vertical_gate else 0)
    gate_enabled = bool(gate_cfg) and gate_cfg.get("enabled") is not False

    if "segments" in boundary:
        for kind, boxes in (("Boundary_Wall", boundary["segments"] if boundary.get("enabled") else []),
                            ("Gate_Post", gate_cfg.get("posts", []) if gate_enabled else [])):
            for idx, box in enumerate(boxes, 1):
                w, d = box["width"], box["depth"]
                h = bw_h if kind == "Boundary_Wall" else max(bw_h, gate_h)+.08
                bpy.ops.mesh.primitive_cube_add(size=1, location=(box["x"]+w/2, box["y"]+d/2, h/2))
                obj = bpy.context.active_object
                obj.name = f"Exterior_{kind}_{idx}"
                obj.scale = (w, d, h)
                obj["archgen_wall_id"] = obj.name
                obj["archgen_exterior_feature"] = kind.lower()
                if wall_mat:
                    obj.data.materials.append(wall_mat)
                apply_box_uv_mapping(obj, tile_meters=1.8)
                created.append(obj)
    elif boundary.get("enabled", False):
        # The canonical plot origin is south-west (0, 0); boundary geometry must
        # never be centred around the building or it can cross the entire scene.
        b_segments = []
        for side in ("south", "north", "west", "east"):
            vertical = side in {"west", "east"}
            span = pd if vertical else pw
            boundary_axis = (pw if side == "east" else 0.0) if vertical else (pd if side == "north" else 0.0)
            intervals = [(0.0, span)]
            if gate_enabled and side == gate_side:
                gate_center = gate_y if vertical else gate_x
                intervals = [(0.0, max(0.0, gate_center - gate_w / 2)),
                             (min(span, gate_center + gate_w / 2), span)]
            for start, end in intervals:
                if end - start > 0.05:
                    center = (start + end) / 2
                    b_segments.append((boundary_axis, center, bw_t, end - start) if vertical
                                      else (center, boundary_axis, end - start, bw_t))
        for idx, (bx, by, b_w, b_d) in enumerate(b_segments):
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(bx, by, bw_h / 2.0))
            bw_obj = bpy.context.active_object
            bw_obj.name = f"Exterior_Boundary_Wall_{idx+1}"
            bw_obj["archgen_wall_id"] = bw_obj.name
            bw_obj["archgen_exterior_feature"] = "boundary_wall"
            bw_obj.scale = (b_w, b_d, bw_h)
            if wall_mat:
                bw_obj.data.materials.append(wall_mat)
            apply_box_uv_mapping(bw_obj, tile_meters=1.8)
            created.append(bw_obj)

    if gate_enabled and not gate_cfg.get("host_door_id"):
        gate_obj = _try_import_gate_model(gate_x, gate_y, 0.0, gate_w, gate_h)
        if gate_obj is None:
            bpy.ops.mesh.primitive_cube_add(size=1.0, location=(gate_x, gate_y, gate_h / 2.0))
            gate_obj = bpy.context.active_object
            gate_obj.name = "Exterior_Entrance_Gate"
            gate_obj.scale = (gate_w, 0.06, gate_h)
            if gate_mat:
                gate_obj.data.materials.append(gate_mat)
            apply_box_uv_mapping(gate_obj, tile_meters=1.2)
        gate_obj.rotation_euler.z = math.radians(90 if vertical_gate else 180 if gate_side == "north" else 0)
        gate_obj["archgen_exterior_feature"] = "main_gate"
        created.append(gate_obj)

    if drive_cfg and min(drive_d, drive_w) > 0.05:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(drive_x0 + drive_w / 2, drive_y0 + drive_d / 2.0, -0.01))
        drive_obj = bpy.context.active_object
        drive_obj.name = "Exterior_Driveway_Paving"
        drive_obj.scale = (drive_w, drive_d, 0.02)
        if drive_mat:
            drive_obj.data.materials.append(drive_mat)
        apply_box_uv_mapping(drive_obj, tile_meters=1.5)
        created.append(drive_obj)

    if entrance_path_cfg and entrance_path_cfg.get("enabled", True):
        start = entrance_path_cfg.get("start", {})
        end = entrance_path_cfg.get("end", {})
        points = [start, *entrance_path_cfg.get("via", []), end]
        for index, (start, end) in enumerate(zip(points, points[1:])):
            start_x = float(start.get("x", gate_x))
            start_y = float(start.get("y", gate_y))
            end_x = float(end.get("x", start_x))
            end_y = float(end.get("y", sb_f))
            clipped_start = clip_path_start_after_driveway(
                start_x, start_y, end_x, end_y, drive_x0, drive_y0, drive_w, drive_d,
            ) if drive_cfg and min(drive_d, drive_w) > 0.05 else (start_x, start_y)
            if clipped_start is None:
                continue
            start_x, start_y = clipped_start
            path_w = max(0.8, float(entrance_path_cfg.get("width", 1.2)))
            delta_x, delta_y = end_x - start_x, end_y - start_y
            path_length = math.hypot(delta_x, delta_y)
            if path_length > 0.05:
                # Keep the path surface above the exterior foundation (-0.02 m)
                # but just below the room's finished floor (0.0 m). This prevents
                # diagonal path corners from painting over the entrance room floor.
                bpy.ops.mesh.primitive_cube_add(
                    size=1.0,
                    location=((start_x + end_x) / 2.0, (start_y + end_y) / 2.0, -0.012),
                    rotation=(0.0, 0.0, math.atan2(delta_y, delta_x)),
                )
                path_obj = bpy.context.active_object
                path_obj.name = f"Exterior_Main_Entrance_Path_{index}" if index else "Exterior_Main_Entrance_Path"
                path_obj.scale = (path_length, path_w, 0.02)
                if drive_mat:
                    path_obj.data.materials.append(drive_mat)
                apply_box_uv_mapping(path_obj, tile_meters=1.0)
                created.append(path_obj)

    return created


