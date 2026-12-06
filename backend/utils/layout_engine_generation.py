"""Top-level layout generation and floor-program distribution."""

import copy
import math
import uuid
from typing import Any, Dict, List, Optional, Tuple

from utils.architectural_schema_v3 import (
    MIN_ROOM_DIMENSIONS,
    VALID_ORIENTATIONS,
    VALID_ROOM_TYPES,
    VALID_STYLES,
    ft_to_m,
    m_to_ft,
)
from utils.stair_geometry import minimum_stair_dimensions, stair_approach_box, stair_side_passage_boxes
from utils.compact_home_layout import plan_across_plot_stair, plan_compact_home, plan_compact_landing_home
from utils.architectural_concepts import STRATEGIES, STYLE_PROFILES, design_similarity, normalize_style
from utils.layout_concept_packing import pack_concept
from utils.residential_room_sizing import add_upper_gallery, shared_bathrooms, size_rooms, upper_bathroom_layout_error
from utils.upper_floor_projection import normalize_projection, project_upper_floor

class LayoutGenerationMixin:
    def generate_layout(self, requirements: Dict[str, Any]) -> Dict[str, Any]:
        """Prefer validated concept candidates and retain the proven compact solver."""
        if int(requirements.get("floors", 1)) > 1 and requirements.get("stair_placement", "auto") == "auto":
            try:
                return self._generate_with_layout_strategy(requirements)
            except ValueError as dedicated_error:
                try:
                    return self._generate_with_layout_strategy({**requirements, "stair_placement": "integrated"})
                except ValueError:
                    raise dedicated_error from None
        return self._generate_with_layout_strategy(requirements)

    def _generate_with_layout_strategy(self, requirements: Dict[str, Any]) -> Dict[str, Any]:
        style = normalize_style(requirements.get("style", "modern"))
        profile = STYLE_PROFILES.get(style)
        wanted = requirements.get("layout_strategy")
        if wanted not in STRATEGIES:
            wanted = profile[1] if profile else None
        projection = requirements.get("upper_projection")
        if isinstance(projection, dict) and projection.get("mode") != "none" and not wanted:
            wanted = "central"
        if not wanted or requirements.get("compact_layout"):
            return self._generate_sized_layout(requirements)

        from utils.architectural_preflight import validate_and_repair_design

        previous = requirements.get("reference_design")
        previous = previous if isinstance(previous, dict) and previous.get("architecture") else None
        alternatives = list(dict.fromkeys((wanted, "central", "mixed")))
        for strategy in alternatives:
            candidates = []
            variants = (1, 0) if style in {"brutalist", "contemporary"} and int(requirements.get("floors", 1)) > 1 else (0, 1)
            for variant in variants:
                try:
                    draft = self._generate_sized_layout(requirements, strategy, variant)
                    draft, report = validate_and_repair_design(draft)
                    if not report["critical_errors"]:
                        candidates.append(draft)
                except ValueError:
                    continue
            if candidates:
                def score(candidate):
                    architecture = candidate["architecture"]
                    missed = len(architecture["adjacency_preferences"]) - architecture["adjacency_matched"]
                    return (
                        missed,
                        1-architecture["wet_core_alignment"],
                        design_similarity(previous, candidate) if previous else 0,
                    )

                chosen = min(candidates, key=score)
                chosen["architecture"]["requested_strategy"] = wanted
                if previous:
                    chosen["architecture"]["similarity_to_reference"] = round(design_similarity(previous, chosen), 3)
                return chosen
        fallback = self._generate_sized_layout(requirements)
        fallback["architecture"]["requested_strategy"] = wanted
        return fallback

    def _generate_sized_layout(self, requirements, strategy=None, variant=0):
        integrated = requirements.get("stair_placement") == "integrated" and int(requirements.get("floors", 1)) > 1
        host_bands = (False, True) if integrated and not strategy else (False,)
        if integrated and not strategy and requirements.get("stair_type", "u_shaped") == "u_shaped" and not requirements.get("room_dimensions"):
            host_bands += ("across",)
        wall_options = (True, False) if integrated and requirements.get("stair_type", "u_shaped") == "u_shaped" else (False,)
        for host_band in host_bands:
            for prefer_wall in wall_options:
                if host_band == "across" and prefer_wall:
                    continue
                try:
                    return self._generate_sized_candidate(
                        requirements, strategy, variant, integrated_host_band=host_band, prefer_stair_wall=prefer_wall,
                    )
                except ValueError:
                    if host_band == host_bands[-1] and prefer_wall == wall_options[-1]:
                        raise

    def _generate_sized_candidate(self, requirements, strategy, variant, *, integrated_host_band, prefer_stair_wall):
        from utils.architectural_preflight import validate_and_repair_design

        explicit_dimensions = requirements.get("room_dimensions")
        if (not strategy and not explicit_dimensions and int(requirements.get("floors", 1)) == 2
                and requirements.get("stair_type", "u_shaped") == "u_shaped"
                and requirements.get("stair_placement", "auto") != "integrated"
                and requirements.get("strict_floor_program") and not requirements.get("upper_projection")
                and 4 <= len(requirements.get("rooms") or ()) <= 6):
            try:
                paired = self._generate_layout(requirements, compact_landing=True)
                if paired is not None:
                    paired, report = validate_and_repair_design(paired, generated_furniture=True)
                    if not report["critical_errors"] and not upper_bathroom_layout_error(paired):
                        return paired
            except ValueError:
                pass
        if explicit_dimensions or not requirements.get("compact_layout"):
            try:
                sized = self._generate_layout(requirements, strategy, variant, size_residential_rooms=True,
                                              integrated_host_band=integrated_host_band, prefer_stair_wall=prefer_stair_wall)
                sized, report = validate_and_repair_design(sized, generated_furniture=True)
                if not report["critical_errors"] and not upper_bathroom_layout_error(
                    sized, requested=explicit_dimensions or (),
                ):
                    return sized
            except ValueError:
                if explicit_dimensions:
                    raise
            if explicit_dimensions:
                raise ValueError("The requested room dimensions could not be fitted with clear access and floor support.")
        fallback = self._generate_layout(requirements, strategy, variant, integrated_host_band=integrated_host_band,
                                         prefer_stair_wall=prefer_stair_wall)
        fallback, report = validate_and_repair_design(fallback, generated_furniture=True)
        bathroom_error = upper_bathroom_layout_error(fallback)
        if bathroom_error:
            raise ValueError(bathroom_error)
        requested_projection = fallback["architecture"]["upper_projection"]["mode"] != "none"
        projection_errors = [message for message in report["critical_errors"]
                             if requested_projection or "projection" in message.lower()]
        if projection_errors:
            raise ValueError(projection_errors[0])
        if report["critical_errors"] and (
            requirements.get("stair_placement") == "integrated"
            or any("continuous 0.80 m walking path" in error for error in report["critical_errors"])
        ):
            raise ValueError(report["critical_errors"][0])
        return fallback

    def _generate_layout(self, requirements, strategy=None, variant=0, size_residential_rooms=False, *,
                         integrated_host_band=False, prefer_stair_wall=False, compact_landing=False):
        """
        Generates a complete Architectural JSON v3.0 document from high-level requirements.
        """
        proj_name = requirements.get("project_name", "ArchiGen Residential Home")
        style = normalize_style(requirements.get("style", "modern"))
        if style not in VALID_STYLES:
            style = "modern"
        profile = STYLE_PROFILES.get(style)

        orientation = str(requirements.get("orientation", "south")).lower()
        if orientation not in VALID_ORIENTATIONS:
            orientation = "south"
        projection = normalize_projection(requirements.get("upper_projection"), orientation)

        floors_count = int(requirements.get("floors", 1))
        if projection["mode"] != "none" and floors_count < 2:
            raise ValueError("An upper-floor projection requires at least two storeys.")
        if floors_count < 1 or floors_count > 4:
            raise ValueError(
                f"Requested {floors_count} floors, but this residential generator supports 1 to 4 floors."
            )

        # 1. Site and Plot
        raw_plot = requirements.get("plot", {})
        raw_pw = float(raw_plot.get("width", 36.0 if self.is_feet else 12.0))
        raw_pd = float(raw_plot.get("depth", 54.0 if self.is_feet else 18.0))

        plot_w = round(self._to_meters(raw_pw) if raw_pw > 20 and not self.is_feet else (ft_to_m(raw_pw) if self.is_feet else raw_pw), 2)
        plot_d = round(self._to_meters(raw_pd) if raw_pd > 20 and not self.is_feet else (ft_to_m(raw_pd) if self.is_feet else raw_pd), 2)

        # 2. Extract Requested Rooms
        req_room_inputs = requirements.get("rooms", [])
        norm_room_types = self._normalize_requested_rooms(req_room_inputs, requirements, floors_count)

        # The requested plot is a hard boundary, not a suggestion.  Previous
        # code silently enlarged smaller valid plots (an 11 x 12 m request
        # became 11 x 14 m), so both the scale and resulting room geometry no
        # longer matched the user's approved plan.
        if plot_w < 6.0 or plot_d < 6.0:
            raise ValueError(
                f"Plot {plot_w:.2f} x {plot_d:.2f} m is too small for a safe residential layout."
            )

        # Use explicit wizard setbacks when supplied; otherwise use safe
        # residential defaults. Structured constraints are canonical metres.
        requested_setbacks = requirements.get("setbacks")
        requested_setbacks = requested_setbacks if isinstance(requested_setbacks, dict) else {}
        sb_front = round(float(requested_setbacks.get("front", min(plot_d * 0.18, 3.5))), 2)
        sb_back = round(float(requested_setbacks.get("back", min(plot_d * 0.12, 2.5))), 2)
        sb_left = round(float(requested_setbacks.get("left", min(plot_w * 0.10, 1.5))), 2)
        sb_right = round(float(requested_setbacks.get("right", min(plot_w * 0.10, 1.5))), 2)

        bldg_w = round(plot_w - sb_left - sb_right, 2)
        bldg_d = round(plot_d - sb_front - sb_back, 2)
        max_coverage = requirements.get("max_coverage")
        if max_coverage not in (None, ""):
            allowed_area = plot_w * plot_d * float(max_coverage) / 100.0
            if bldg_w > 0 and bldg_w * bldg_d > allowed_area:
                bldg_d = round(allowed_area / bldg_w, 2)
                sb_back = round(plot_d - sb_front - bldg_d, 2)
        if bldg_w < 3.0 or bldg_d < 3.0:
            raise ValueError(
                "The selected setbacks and maximum coverage leave too little buildable area."
            )
        wall_t = 0.20
        slab_t = 0.22
        floor_h = 3.0

        # 3. Generate every requested floor. Room allocation, aligned vertical
        # circulation, openings, and furniture all use the same floor list so a
        # three/four-storey request cannot silently collapse to two storeys.
        room_groups = self._split_rooms_across_floors(norm_room_types, floors_count)
        stair_placement = requirements.get("stair_placement", "auto")
        stair_type = requirements.get("stair_type", "u_shaped")
        access_depth = 1.35 if size_residential_rooms else 1.0
        multiple_upper_bathrooms = [sum(room["type"] == "bathroom" for room in group) >= 2
                                    for group in room_groups[1:]]
        prefer_side_passage = (size_residential_rooms and requirements.get("strict_floor_program")
                               and not requirements.get("room_dimensions") and stair_type == "u_shaped"
                               and stair_placement != "integrated" and not any(multiple_upper_bathrooms))
        if floors_count > 1:
            # Reserve circulation before packing the occupied rooms. Searching
            # afterwards used to put the upper-floor void inside a bedroom.
            for level, group in enumerate(room_groups):
                if stair_placement == "integrated":
                    group[:] = [room for room in group if room["type"] != "stair_lobby"]
                    continue
                if not any(room["type"] == "stair_lobby" for room in group):
                    group.insert(0, {
                        "type": "stair_lobby", "name": "Stair Lobby",
                        "raw": {"id": f"stair_lobby_l{level}", "floor": level,
                                "notes": "Reserved vertical circulation"},
                    })
                if stair_type != "u_shaped":
                    minimum = minimum_stair_dimensions(stair_type, rise=floor_h)
                    for room in group:
                        if room["type"] == "stair_lobby":
                            room["raw"] = {**room["raw"], "stair_lobby_minimum": (
                                max(2.7, minimum["width"] + 0.9 + (access_depth if stair_type == "l_shaped" else 0)),
                                minimum["depth"] + access_depth * (2 if stair_type == "straight" else 1) + 0.6,
                            )}
                elif prefer_side_passage or (level > 0 and multiple_upper_bathrooms[level - 1]):
                    lobby_width = 3.50 if prefer_side_passage else 3.60
                    for room in group:
                        if room["type"] == "stair_lobby":
                            # Leave a side route to the shared hall beyond the
                            # void and the rear flight, including wall faces.
                            room["raw"] = {**room["raw"], "stair_lobby_minimum": (lobby_width, 4.7)}
        compact_plan = None
        if compact_landing:
            compact_plan = plan_compact_landing_home(self, room_groups, bldg_w, bldg_d, sb_left, sb_front, floor_h, orientation)
            if compact_plan is None:
                return None
        if (
            compact_plan is None and requirements.get("compact_layout") and not requirements.get("room_dimensions")
            and stair_type == "u_shaped" and stair_placement != "integrated"
        ):
            compact_plan = plan_compact_home(self, room_groups, bldg_w, bldg_d, sb_left, sb_front, floor_h, orientation)
        if integrated_host_band == "across":
            compact_plan = plan_across_plot_stair(self, room_groups, bldg_w, bldg_d, sb_left, sb_front, floor_h, orientation)
            if not compact_plan:
                raise ValueError("The floor program cannot fit a shared transverse stair and its landing. Increase the buildable area or reduce the room count.")
        rooms_by_level: List[List[Dict[str, Any]]] = compact_plan[0] if compact_plan else []
        for level, room_group in enumerate([] if compact_plan else room_groups):
            if strategy:
                level_rooms = pack_concept(
                    self, room_group, strategy, bldg_w, bldg_d, sb_left, sb_front,
                    level, variant, orientation,
                )
            elif integrated_host_band and floors_count > 1:
                minimum = minimum_stair_dimensions(stair_type, rise=floor_h)
                level_rooms = self._layout_integrated_stair_band(
                    room_group, bldg_w, bldg_d, sb_left, sb_front, level,
                    stair_width=2.20 if stair_type == "u_shaped" else minimum["width"],
                )
            elif stair_placement == "integrated" and floors_count > 1:
                level_rooms = self._layout_room_grid(
                    room_group, bldg_w, bldg_d, sb_left, sb_front, level,
                )
            else:
                level_rooms, _ = self._layout_floor_rooms(
                    room_types=room_group, bldg_w=bldg_w, bldg_d=bldg_d,
                    sb_left=sb_left, sb_front=sb_front, floor_idx=level,
                    has_stairs=False, style=style, wall_t=wall_t,
                )
            if not compact_plan:
                for room in level_rooms:
                    if room["type"] in {"balcony", "terrace"}:
                        room["open_air"] = True
            self._namespace_floor_room_ids(level_rooms, level)
            rooms_by_level.append(level_rooms)

        if projection["mode"] != "none":
            project_upper_floor(rooms_by_level[0], rooms_by_level[1], projection)

        stair_core = compact_plan[1] if compact_plan else self._find_aligned_stair_core(
            rooms_by_level, sb_left, sb_front, bldg_w, bldg_d, floor_h,
            access_depth=access_depth, stair_type=stair_type, placement=stair_placement,
            entry_side=orientation if integrated_host_band else None, prefer_wall=prefer_stair_wall,
            prefer_side_passage=prefer_side_passage,
        ) if floors_count > 1 else None
        if compact_plan and stair_core:
            stair_core.setdefault("placement", "dedicated")
        if size_residential_rooms and not compact_plan:
            if stair_core:
                for level, rooms in enumerate(rooms_by_level[1:], 1):
                    add_upper_gallery(self, rooms, stair_core, level)
            size_rooms(rooms_by_level, stair_core, orientation, conservative=floors_count == 1 and not strategy,
                       requested=requirements.get("room_dimensions") or (), preserve_stair_side_passage=prefer_side_passage)
        elif not compact_plan and any(len(shared_bathrooms(rooms)) >= 2 for rooms in rooms_by_level[1:]):
            # Retain automatic sizing on the fallback for floors whose shared
            # bathrooms would otherwise span a whole packing band.
            size_rooms(rooms_by_level, stair_core, orientation)
        elif not compact_landing and not requirements.get("room_dimensions"):
            size_rooms(rooms_by_level, stair_core, orientation,
                       room_types={"bathroom", "master_bathroom", "powder_room"})
        connection_preferences = requirements.get("connection_preferences", [])
        floors_data = []
        for level, level_rooms in enumerate(rooms_by_level):
            floor_id = self._floor_id(level)
            elevation = round(level * floor_h, 3)
            walls = self._compute_floor_walls(
                level_rooms, wall_t, sb_left, sb_front, bldg_w, bldg_d,
            )
            self._namespace_floor_wall_ids(walls, level)
            stair_zones = None
            if stair_core:
                approaches = []
                if level < floors_count - 1:
                    approaches.append(stair_approach_box(stair_core))
                if level > 0:
                    approaches.append(stair_approach_box(stair_core, upper=True))
                stair_zones = [{
                    **stair_core,
                    "dimensions": stair_core["opening_dimensions"] if level > 0 else stair_core["dimensions"],
                    "approaches": approaches,
                }]
            doors = self._generate_doors(
                level_rooms, walls, is_ground=level == 0,
                connection_preferences=connection_preferences,
                stair_zones=stair_zones,
                entrance_side=orientation,
                open_plan=strategy == "open_plan" or (compact_landing and requirements.get("open_plan", False)),
                check_exterior_path=bool(strategy) or size_residential_rooms,
                prefer_stair_entry=size_residential_rooms,
            )
            windows = self._generate_concept_windows(level_rooms, walls, orientation, profile[-1] if profile else 1) if strategy or (size_residential_rooms and floors_count > 1) else self._generate_windows(
                level_rooms, walls, bldg_w, bldg_d, sb_left, sb_front,
            )
            self._namespace_floor_opening_ids(doors, windows, level)

            stairs = []
            if stair_core and level < floors_count - 1:
                stairs.append(self._stair_between_levels(stair_core, level, floor_h))
            stair_openings = []
            if stair_core and level > 0:
                stair_openings.append({
                    "id": f"stair_opening_l{level}",
                    "position": {
                        "x": stair_core["position"]["x"],
                        "y": stair_core["position"]["y"],
                        "z": elevation,
                    },
                    "dimensions": dict(stair_core["opening_dimensions"]),
                    "type": "stair_void",
                    "configuration": stair_core["configuration"],
                    "run_axis": stair_core.get("run_axis", "y"),
                    **({"start_side": stair_core["start_side"]} if "start_side" in stair_core else {}),
                    "clear_width": stair_core["clear_width"],
                    "landing_depth": stair_core["landing_depth"],
                    "access_depth": stair_core["access_depth"],
                    "steps": stair_core["steps"],
                    "serves_stair_id": f"stair_l{level - 1}_l{level}",
                })
            furniture = self._place_furniture_for_rooms(
                level_rooms, style, elevation=elevation, doors=doors,
                stair_zones=stair_zones,
            )
            floors_data.append({
                "id": floor_id,
                "level": level,
                "elevation": elevation,
                "floor_height": floor_h,
                "rooms": level_rooms,
                "walls": walls,
                "doors": doors,
                "windows": windows,
                "stairs": stairs,
                "stair_openings": stair_openings,
                "stair_core": copy.deepcopy(stair_core) if stair_core else None,
                "furniture": furniture,
                "ceiling": {
                    "type": "cove_recessed" if level == 0 else "flat",
                    "height": floor_h - (0.12 if level == 0 else 0.10),
                },
            })

        ground_rooms = rooms_by_level[0]
        ground_doors = floors_data[0]["doors"]

        # 5. Roof Structure
        roof_type = requirements.get("roof_type") or (profile[0] if profile else "parapet" if style in ["modern", "minimalist"] else "gable")
        top_elevation = floor_h * floors_count
        roof_data = {
            "type": roof_type,
            "elevation": top_elevation,
            "height": {"flat": .22, "parapet": .90, "gable": 1.55, "hip": 1.30, "shed": 1.05}.get(roof_type, .22),
            "overhang": .48 if style in {"tropical", "scandinavian"} else .20,
            "material": "concrete_slab" if roof_type in {"flat", "parapet"} else "terracotta" if style == "mediterranean" else "dark_shingle",
        }

        # 6. Exterior Features
        road_side = orientation
        garage_room = next((r for r in ground_rooms if r.get("type") == "garage"), None)
        main_door = next((d for d in ground_doors if d.get("type") == "main_entrance"), None)
        entrance_position = dict(
            (main_door or {}).get("position")
            or {"x": round(sb_left + bldg_w * 0.45, 2), "y": round(sb_front, 2), "z": 0.0}
        )
        entrance_width = float((main_door or {}).get("width", 1.10))
        entrance_height = float((main_door or {}).get("height", 2.20))
        horizontal_frontage = orientation in {"north", "south"}
        frontage_span = plot_w if horizontal_frontage else plot_d
        entrance_axis = float(entrance_position["x" if horizontal_frontage else "y"])
        vehicle_door = next((door for door in ground_doors
                             if door.get("type") == "garage_door" and door.get("wall_side") == orientation), None)
        driveway_axis = float(vehicle_door["position"]["x" if horizontal_frontage else "y"]) if vehicle_door else entrance_axis
        garage_axis = "width" if horizontal_frontage else "depth"
        driveway_span = min(frontage_span, float(garage_room["dimensions"][garage_axis]) if garage_room else 3.8)
        driveway_start = min(max(0.0, driveway_axis - driveway_span / 2), frontage_span - driveway_span)
        gate_width = min(3.6, driveway_span)
        gate_start = driveway_start + (driveway_span - gate_width) / 2
        if horizontal_frontage:
            boundary_y = plot_d if orientation == "north" else 0.0
            gate_position = {"x": round(gate_start, 2), "y": boundary_y, "z": 0.0}
            gate_center = {"x": round(gate_start + gate_width / 2, 2), "y": boundary_y}
            driveway_depth = sb_back if orientation == "north" else sb_front
            driveway_position = {"x": round(driveway_start, 2), "y": round(plot_d - driveway_depth, 2) if orientation == "north" else 0.0, "z": 0.0}
            driveway_width = driveway_span
        else:
            boundary_x = plot_w if orientation == "east" else 0.0
            gate_position = {"x": boundary_x, "y": round(gate_start, 2), "z": 0.0}
            gate_center = {"x": boundary_x, "y": round(gate_start + gate_width / 2, 2)}
            driveway_width = sb_right if orientation == "east" else sb_left
            driveway_depth = driveway_span
            driveway_position = {"x": round(plot_w - driveway_width, 2) if orientation == "east" else 0.0, "y": round(driveway_start, 2), "z": 0.0}

        exterior_data = {
            "facade_style": style,
            "main_entrance": {
                "door_id": (main_door or {}).get("id"),
                "position": entrance_position,
                "width": round(entrance_width, 2),
                "height": round(entrance_height, 2),
            },
            "gate": {
                "position": gate_position,
                "width": round(gate_width, 2),
                "height": 2.0,
                "side": orientation,
                "axis": "x" if horizontal_frontage else "y",
                "rotation": 0 if horizontal_frontage else 90,
                "asset": "architecture/doors/exterior/Gate.glb",
            },
            "entrance_path": {
                "start": gate_center,
                "end": {
                    "x": round(float(entrance_position.get("x", gate_center["x"])), 2),
                    "y": round(float(entrance_position.get("y", sb_front)), 2),
                },
                "width": 1.2,
            },
            "boundary_wall": {
                "enabled": True,
                "height": 2.1,
                "thickness": 0.15,
            },
            "driveway": {
                "position": driveway_position,
                "width": round(driveway_width, 2),
                "depth": round(driveway_depth, 2),
            },
            "landscape": {
                "lawn_enabled": True,
                "patio_depth": 2.4,
            },
        }

        # Collect top-level rooms, doors, windows, furniture for backward compatibility
        top_rooms = []
        top_doors = []
        top_windows = []
        top_furniture = []
        for fl in floors_data:
            top_rooms.extend(fl.get("rooms", []))
            top_doors.extend(fl.get("doors", []))
            top_windows.extend(fl.get("windows", []))
            top_furniture.extend(fl.get("furniture", []))

        doc = {
            "schema_version": "3.0",
            "version": "2.0",  # backward compat
            "project": {
                "name": proj_name,
                "unit": "meters",
                "display_unit": self.unit,
                "style": style,
                "orientation": orientation,
            },
            "site": {
                "plot": {"width": plot_w, "depth": plot_d},
                "road": {"side": road_side, "width": 6.0},
                "setbacks": {
                    "front": sb_front,
                    "back": sb_back,
                    "left": sb_left,
                    "right": sb_right,
                },
            },
            "building": {
                "width": bldg_w,
                "depth": bldg_d,
                "wall_thickness": wall_t,
                "slab_thickness": slab_t,
                "floor_height": floor_h,
                "floors": floors_count,
            },
            "floors": floors_data,
            # Top-level exports ensuring Three.js and legacy routes work seamlessly
            "rooms": top_rooms,
            "doors": top_doors,
            "windows": top_windows,
            "furniture": top_furniture,
            "roof": roof_data,
            "exterior": exterior_data,
            "architecture": {
                "layout_strategy": strategy or "existing",
                "upper_projection": projection,
                "circulation": {"courtyard": "ring", "linear": "gallery"}.get(strategy, "spine" if strategy else "existing"),
                "adjacency_preferences": [list(pair) for pair in connection_preferences if isinstance(pair, (tuple, list)) and len(pair) == 2],
            },
            "validation": {
                "status": "valid",
                "errors": [],
                "warnings": [],
            },
        }

        return doc

    def _normalize_requested_rooms(
        self,
        raw_rooms: Any,
        requirements: Dict[str, Any],
        floors_count: int
    ) -> List[Dict[str, Any]]:
        """Extracts and normalizes all requested rooms with standard types and metadata."""
        room_types = []

        if isinstance(raw_rooms, list) and raw_rooms:
            for item in raw_rooms:
                if isinstance(item, dict):
                    rtype = str(item.get("type", item.get("name", "Room"))).lower()
                    rname = str(item.get("name", item.get("type", "Room")))
                else:
                    rtype = str(item).lower()
                    rname = str(item).title()

                clean_type = self._classify_room_type(rtype)
                if clean_type not in VALID_ROOM_TYPES:
                    raise ValueError(f"Space '{rname or 'Unnamed'}' needs a supported residential room type.")
                room_types.append({"type": clean_type, "name": rname, "raw": item if isinstance(item, dict) else {}})
        else:
            # Infer from requirements counts
            num_beds = int(requirements.get("bedrooms", 2 if floors_count == 1 else 3))
            num_baths = int(requirements.get("bathrooms", 2))
            has_living = requirements.get("has_living", True)
            has_kitchen = requirements.get("has_kitchen", True)
            has_dining = requirements.get("has_dining", True)
            has_garage = bool(requirements.get("garage", False))
            has_office = bool(requirements.get("office", False))

            if has_garage:
                room_types.append({"type": "garage", "name": "Garage", "raw": {}})
            if has_living:
                room_types.append({"type": "living_room", "name": "Living Room", "raw": {}})
            if has_dining:
                room_types.append({"type": "dining_room", "name": "Dining Room", "raw": {}})
            if has_kitchen:
                room_types.append({"type": "kitchen", "name": "Kitchen", "raw": {}})
            if has_office:
                room_types.append({"type": "home_office", "name": "Office / Study", "raw": {}})

            room_types.append({"type": "master_bedroom", "name": "Master Bedroom", "raw": {}})
            for i in range(1, num_beds):
                room_types.append({"type": "bedroom", "name": f"Bedroom {i+1}", "raw": {}})

            room_types.append({"type": "master_bathroom", "name": "Master Ensuite", "raw": {}})
            for i in range(1, num_baths):
                room_types.append({"type": "bathroom", "name": f"Bathroom {i+1}", "raw": {}})

        # Older layouts automatically gained living/kitchen/bathroom spaces.
        # Explicit full-design prompts use a strict room program instead: the
        # user's categories and counts are the contract.
        types_present = {r["type"] for r in room_types}
        has_living_or_kitchen_intent = any(t in types_present for t in ["living_room", "kitchen", "dining_room"])
        strict_room_program = bool(requirements.get("strict_room_program", False))
        if not strict_room_program and (len(room_types) >= 3 or (len(room_types) >= 2 and has_living_or_kitchen_intent)):
            if "living_room" not in types_present:
                room_types.insert(0, {"type": "living_room", "name": "Living Room", "raw": {}})
            if "kitchen" not in types_present:
                room_types.append({"type": "kitchen", "name": "Kitchen", "raw": {}})
            if "bathroom" not in types_present and "master_bathroom" not in types_present:
                room_types.append({"type": "bathroom", "name": "Bathroom", "raw": {}})

        return room_types

    def _classify_room_type(self, s: str) -> str:
        s = s.lower().replace(" ", "_")
        if "garage" in s:
            return "garage"
        if "stair_lobby" in s or "stair lobby" in s:
            return "stair_lobby"
        if "drawing" in s:
            return "drawing_room"
        if "prayer" in s:
            return "prayer_room"
        if "storage" in s or "store_room" in s:
            return "storage_room"
        if "servant" in s:
            return "servant_room"
        if "balcony" in s:
            return "balcony"
        if "terrace" in s:
            return "terrace"
        if "garden" in s:
            return "garden"
        if "master" in s and "bed" in s:
            return "master_bedroom"
        if "master" in s and ("bath" in s or "wash" in s or "toilet" in s):
            return "master_bathroom"
        if "bed" in s or "guest" in s:
            return "bedroom"
        if "bath" in s or "wash" in s or "toilet" in s or "powder" in s:
            return "bathroom"
        if "kitchen" in s or "kitch" in s:
            return "kitchen"
        if "dining" in s:
            return "dining_room"
        if "office" in s or "study" in s or "work" in s:
            return "home_office"
        if "living" in s or "lounge" in s or "great" in s or "drawing" in s:
            return "living_room"
        if "foyer" in s or "entry" in s:
            return "foyer"
        if s in {"hall", "landing", "upper_landing", "circulation", "circulation_hall"}:
            return "hallway"
        if "laundry" in s or "utility" in s:
            return "laundry"
        return s

    @staticmethod
    def _floor_id(level: int) -> str:
        labels = {0: "ground_floor", 1: "first_floor", 2: "second_floor", 3: "third_floor"}
        return labels.get(level, f"floor_{level}")

    def _split_rooms_across_floors(
        self, room_types: List[Dict[str, Any]], floors_count: int
    ) -> List[List[Dict[str, Any]]]:
        """Zone the requested program across every storey without inventing rooms."""
        if floors_count <= 1:
            return [list(room_types)]
        if len(room_types) < floors_count:
            raise ValueError(
                f"A {floors_count}-floor home needs at least one requested space per floor; "
                f"only {len(room_types)} spaces were provided."
            )

        buckets: List[List[Dict[str, Any]]] = [[] for _ in range(floors_count)]
        unassigned: List[Dict[str, Any]] = []

        def explicit_level(value: Any) -> Optional[int]:
            if value is None:
                return None
            text = str(value).strip().lower().replace("_", " ")
            aliases = {
                "ground": 0, "ground floor": 0, "first": 1, "first floor": 1,
                "second": 2, "second floor": 2, "third": 3, "third floor": 3,
            }
            if text in aliases:
                return min(aliases[text], floors_count - 1)
            try:
                return max(0, min(floors_count - 1, int(float(text))))
            except (TypeError, ValueError):
                return None

        for room in room_types:
            level = explicit_level(room.get("raw", {}).get("floor"))
            if level is None:
                unassigned.append(room)
            else:
                buckets[level].append(room)

        public_types = {"garage", "living_room", "dining_room", "kitchen", "foyer", "laundry"}
        public = [room for room in unassigned if room["type"] in public_types]
        private = [room for room in unassigned if room["type"] not in public_types]
        buckets[0].extend(public)

        upper_levels = list(range(1, floors_count))
        upper_cursor = 0
        ground_has_bed = any("bed" in room["type"] for room in buckets[0])
        ground_has_bath = any("bath" in room["type"] for room in buckets[0])
        for room in private:
            room_type = room["type"]
            if room_type == "bathroom" and (ground_has_bed or not ground_has_bath):
                buckets[0].append(room)
                ground_has_bath = True
                continue
            if room_type == "home_office" and len(buckets[0]) < 4:
                buckets[0].append(room)
                continue
            level = upper_levels[upper_cursor % len(upper_levels)]
            buckets[level].append(room)
            upper_cursor += 1

        # Every requested storey must be usable. Move a non-garage room from the
        # fullest level when automatic zoning left a level empty.
        for level in range(floors_count):
            if buckets[level]:
                continue
            donors = sorted(range(floors_count), key=lambda idx: len(buckets[idx]), reverse=True)
            moved = None
            for donor_level in donors:
                if len(buckets[donor_level]) <= 1:
                    continue
                moved = next(
                    (
                        room for room in reversed(buckets[donor_level])
                        if room["type"] != "garage"
                        and not room.get("raw", {}).get("strict_floor")
                    ),
                    None,
                )
                if moved:
                    buckets[donor_level].remove(moved)
                    buckets[level].append(moved)
                    break
            if not moved:
                raise ValueError(
                    f"Floor level {level} has no requested room. Add a room to that floor "
                    "instead of moving a room that was explicitly assigned elsewhere."
                )
        return buckets

    def _split_rooms_by_floor(
        self, room_types: List[Dict[str, Any]], floors_count: int
    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        """Backward-compatible two-bucket view used by older callers."""
        groups = self._split_rooms_across_floors(room_types, floors_count)
        return groups[0], [room for group in groups[1:] for room in group]

    @staticmethod
    def _namespace_floor_room_ids(rooms: List[Dict[str, Any]], level: int) -> None:
        seen: Dict[str, int] = {}
        id_map: Dict[str, str] = {}
        for room in rooms:
            original = str(room.get("id") or room.get("type") or "room")
            base = original
            if level > 0 and not base.endswith(f"_l{level}"):
                base = f"{base}_l{level}"
            seen[base] = seen.get(base, 0) + 1
            namespaced = base if seen[base] == 1 else f"{base}_{seen[base]:02d}"
            room["id"] = namespaced
            id_map[original] = namespaced

        # Relationship endpoints must follow the canonical floor-scoped IDs.
        # Otherwise upper-floor ensuite ownership points at pre-normalized room
        # IDs and silently becomes unverifiable.
        for room in rooms:
            for key in ("ensuite_id", "ensuite_for_room_id"):
                endpoint = str(room.get(key, ""))
                if endpoint in id_map:
                    room[key] = id_map[endpoint]

    @staticmethod
    def _namespace_floor_wall_ids(walls: List[Dict[str, Any]], level: int) -> None:
        for wall in walls:
            wall["id"] = f"wall_l{level}_{str(wall.get('id') or 'wall').removeprefix('wall_')}"
            wall["floor_level"] = level

    @staticmethod
    def _namespace_floor_opening_ids(
        doors: List[Dict[str, Any]], windows: List[Dict[str, Any]], level: int
    ) -> None:
        for kind, values in (("door", doors), ("window", windows)):
            for index, opening in enumerate(values, 1):
                base = str(opening.get("id") or f"{kind}_{index:02d}")
                opening["id"] = f"{kind}_l{level}_{base.removeprefix(kind + '_')}"
                opening["floor_level"] = level

    def _find_aligned_stair_core(
        self,
        rooms_by_level: List[List[Dict[str, Any]]],
        sb_left: float,
        sb_front: float,
        bldg_w: float,
        bldg_d: float,
        floor_height: float,
        access_depth: float = 1.0,
        stair_type: str = "u_shaped",
        placement: str = "auto",
        entry_side: Optional[str] = None,
        prefer_wall: bool = False,
        prefer_side_passage: bool = False,
    ) -> Dict[str, Any]:
        """Find one clear vertical core contained inside a room on every floor."""
        minimum = minimum_stair_dimensions(stair_type, rise=floor_height, clear_width=1.0)
        stair_w = 2.20 if stair_type == "u_shaped" else minimum["width"]
        stair_d = round(minimum["depth"] + .10, 2)
        margin = .20
        opening_clearance = .16
        approach_offset = max(access_depth + .10, 1.15)
        stair = {
            "position": {"x": 0.0, "y": 0.0, "z": 0.0},
            "dimensions": {"width": stair_w, "depth": stair_d, "height": floor_height},
            "opening_dimensions": {"width": stair_w + opening_clearance, "depth": stair_d + opening_clearance},
            "type": stair_type,
            "steps": minimum["steps"],
            "clear_width": minimum["clear_width"],
            "landing_depth": minimum["landing_depth"],
            "access_depth": access_depth,
        }
        upper_approach = stair_approach_box(stair, upper=True)
        upper_right = max(stair_w + margin, upper_approach[2])
        upper_back = max(stair_d + margin, upper_approach[3])
        host_types = (
            {"hallway", "corridor", "foyer", "living_room", "dining_room"}
            if placement == "integrated" else {"stair_lobby"}
        )
        candidates = []
        min_x = sb_left + margin
        max_x = sb_left + bldg_w - stair_w - margin
        x_positions = {round(min_x + .20 * index, 2) for index in range(int((max_x - min_x + .001) / .20) + 1)}

        def right_edge(room):
            return float(room["position"]["x"]) + float(room["dimensions"]["width"])

        if prefer_wall or prefer_side_passage:
            # Sample the exact offset from either wall as well as the grid.
            for rooms in rooms_by_level if prefer_side_passage else rooms_by_level[:1]:
                for room in rooms:
                    if room.get("type") in host_types:
                        x_positions.add(round(float(room["position"]["x"]) + margin, 2))
                        x_positions.add(round(right_edge(room) - stair_w - margin, 2))
        for x in sorted(x_positions):
            if not min_x - .001 <= x <= max_x + .001:
                continue
            y = sb_front + approach_offset
            while y + stair_d + margin <= sb_front + bldg_d + 0.001:
                containing = []
                for level, rooms in enumerate(rooms_by_level):
                    front = approach_offset if level < len(rooms_by_level) - 1 or stair_type == "u_shaped" else margin
                    right = upper_right if level > 0 else stair_w + margin
                    back = upper_back if level > 0 else stair_d + margin
                    host = next((room for room in rooms if (
                        room.get("type") in host_types
                        and float(room["position"]["x"]) + margin <= x + .001
                        and float(room["position"]["y"]) + front <= y + .001
                        and x + right <= right_edge(room) + .001
                        and y + back <= float(room["position"]["y"]) + float(room["dimensions"]["depth"]) + .001
                    )), None)
                    if not host:
                        containing = []
                        break
                    containing.append(host)
                if containing:
                    penalties = {
                        "hallway": 0, "corridor": 0, "foyer": 0, "stair_lobby": 0, "living_room": 1,
                        "dining_room": 2, "home_office": 3, "bedroom": 7,
                        "master_bedroom": 8, "kitchen": 9, "bathroom": 12, "garage": 12,
                    }
                    use_penalty = sum(penalties.get(str(room.get("type")), 5) for room in containing)
                    # Keep the U stair at the approach end of its lobby. A
                    # building-centre preference pushed its turn landing into
                    # the approach to a door in the lobby's rear wall.
                    front_target = approach_offset + .90 if entry_side == "south" else 0.0
                    front_penalty = sum(abs(y - float(room["position"]["y"]) - front_target) for room in containing)
                    # A straight stair in the side-band plan leaves its walking
                    # lane along the wall shared with the other rooms.
                    cross_penalty = (x - sb_left if entry_side and stair_type == "straight" else
                                     abs((x + stair_w / 2) - (sb_left + bldg_w / 2))) * .05
                    score = (use_penalty * 10 + front_penalty + cross_penalty,)
                    if prefer_side_passage:
                        left_deficit, right_deficit = 0, 0
                        for level, room in enumerate(containing):
                            left, right = stair_side_passage_boxes(stair, upper=level > 0)
                            left_deficit = max(left_deficit, float(room["position"]["x"]) - x - left[0])
                            right_deficit = max(right_deficit, x + right[2] - right_edge(room))
                        score = (round(min(left_deficit, right_deficit), 3), *score)
                    if prefer_wall:
                        # The climb starts on the ground floor. Put that flight
                        # beside its host wall and keep the return on the open side.
                        left_gap = round(x - float(containing[0]["position"]["x"]), 2)
                        right_gap = round(right_edge(containing[0]) - x - stair_w, 2)
                        score = (use_penalty, min(left_gap, right_gap), right_gap > left_gap, *score)
                    candidates.append((score, round(x, 2), round(y, 2), containing))
                y += 0.20
        if not candidates:
            raise ValueError(
                f"The requested floors cannot share a {stair_w:.2f} x {stair_d:.2f} m "
                f"{'integrated stair' if placement == 'integrated' else 'stair in a dedicated lobby'} "
                f"with a {access_depth:.2f} m clear approach on every level. "
                "Increase the plot, reduce room count, or use fewer floors."
            )
        _score, stair_x, stair_y, hosts = min(candidates, key=lambda candidate: candidate[:3])
        start_side = {}
        if placement == "integrated" and stair_type == "u_shaped":
            left_gap = stair_x - float(hosts[0]["position"]["x"])
            right_gap = right_edge(hosts[0]) - stair_x - stair_w
            start_side = {"start_side": "right" if right_gap <= left_gap + .001 else "left"}
        tread_run = min(stair_w, stair_d) if stair_type == "l_shaped" else stair_d
        flight_steps = minimum["steps"] if stair_type == "straight" else minimum["steps"] / 2
        return {
            **stair,
            **start_side,
            "position": {"x": stair_x, "y": stair_y, "z": 0.0},
            "opening_clearance": opening_clearance,
            "configuration": stair_type,
            "placement": "integrated" if placement == "integrated" else "dedicated",
            "risers": minimum["steps"],
            "riser": round(floor_height / minimum["steps"], 4),
            "tread": round((tread_run - minimum["landing_depth"]) / flight_steps, 4),
            "room_ids_by_level": {str(level): host["id"] for level, host in enumerate(hosts)},
            "headroom": 2.10,
        }

    def _stair_between_levels(
        self, stair_core: Dict[str, Any], lower_level: int, floor_height: float
    ) -> Dict[str, Any]:
        stair = copy.deepcopy(stair_core)
        upper_level = lower_level + 1
        stair["id"] = f"stair_l{lower_level}_l{upper_level}"
        stair["position"]["z"] = round(lower_level * floor_height, 3)
        stair["floor_level"] = lower_level
        stair["room_id"] = stair_core.get("room_ids_by_level", {}).get(str(lower_level))
        stair["connects"] = {
            "lower_floor": self._floor_id(lower_level),
            "upper_floor": self._floor_id(upper_level),
        }
        return stair

    # ─── Dynamic Contiguous Spatial Placement ─────────────────────────────────
