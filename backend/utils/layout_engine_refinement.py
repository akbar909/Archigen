"""Gemini-output integration with the deterministic solver."""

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

class RefinementMixin:
    def _rooms_for_explicit_program(
        self,
        raw_rooms: List[Dict[str, Any]],
        constraints: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Reconcile Gemini rooms to the exact deterministic prompt inventory."""
        requested_counts = constraints.get("room_counts", {})
        bedroom_types = {"bedroom", "master_bedroom", "guest_room"}
        bathroom_types = {"bathroom", "master_bathroom"}

        def family(room_type: str) -> str:
            normalized = self._classify_room_type(room_type)
            if normalized in bedroom_types:
                return "bedroom"
            if normalized in bathroom_types:
                return "bathroom"
            return normalized

        available = [room for room in raw_rooms if isinstance(room, dict)]
        selected: List[Dict[str, Any]] = []
        used_indices = set()
        floor_program = constraints.get("floor_room_counts", {})
        labels = {
            "bedroom": "Bedroom",
            "master_bedroom": "Master Bedroom",
            "guest_room": "Guest Room",
            "bathroom": "Bathroom",
            "kitchen": "Kitchen",
            "living_room": "Living Room",
            "dining_room": "Dining Room",
            "garage": "Garage",
            "home_office": "Home Office",
        }

        requested_specs = []
        assigned_totals: Dict[str, int] = {}
        for raw_level, floor_counts in sorted(floor_program.items(), key=lambda value: int(value[0])):
            level = int(raw_level)
            for requested_type, raw_count in floor_counts.items():
                count = max(0, int(raw_count))
                assigned_totals[requested_type] = assigned_totals.get(requested_type, 0) + count
                requested_specs.extend((requested_type, level) for _ in range(count))

        for requested_type, raw_count in requested_counts.items():
            remaining = max(0, int(raw_count) - assigned_totals.get(requested_type, 0))
            requested_specs.extend((requested_type, None) for _ in range(remaining))

        type_ordinals: Dict[str, int] = {}
        type_totals: Dict[str, int] = {}
        for requested_type, _ in requested_specs:
            type_totals[requested_type] = type_totals.get(requested_type, 0) + 1

        for requested_type, level in requested_specs:
            output_type = requested_type
            if requested_type == "bedroom":
                output_type = constraints.get("bedroom_type", "bedroom")

            candidates = [
                (index, room)
                for index, room in enumerate(available)
                if index not in used_indices
                and family(str(room.get("type", room.get("name", "")))) == requested_type
            ]
            # Prefer the exact requested bedroom kind. An unsolicited master
            # bedroom must not become a second sleeping room.
            candidates.sort(key=lambda value: (
                self._classify_room_type(str(value[1].get("type", ""))) != output_type,
                value[0],
            ))

            type_ordinals[requested_type] = type_ordinals.get(requested_type, 0) + 1
            ordinal = type_ordinals[requested_type]
            if candidates:
                source_index, source = candidates[0]
                used_indices.add(source_index)
                room = dict(source)
            else:
                room = {}

            label = labels.get(output_type, output_type.replace("_", " ").title())
            room["id"] = str(room.get("id") or f"requested_{output_type}_{ordinal:02d}")
            room["type"] = output_type
            room["name"] = label if type_totals[requested_type] == 1 else f"{label} {ordinal}"
            if level is not None:
                room["floor"] = level
                room["strict_floor"] = True
            selected.append(room)

        return selected

    def _try_full_bathroom_plan(self, requirements: Dict[str, Any], constraints: Dict[str, Any]) -> Optional[dict]:
        """Try a public/private layout with room for full shared bathrooms."""
        from utils.architectural_preflight import validate_and_repair_design
        from utils.residential_room_sizing import TARGET_SPANS

        rooms = copy.deepcopy(requirements["rooms"])
        baths = [room for room in rooms if room["type"] == "bathroom"]
        plot = requirements["plot"]
        if len(baths) < 2 or min(plot["width"], plot["depth"]) < 13 or constraints.get("layout_strategy"):
            return None
        for room in rooms:
            room.pop("ensuite_id", None)
            kind = room["type"]
            if kind == "bathroom":
                room.pop("ensuite_for_room_id", None)
                room.update(access="shared", preferred_location="back", planning_minimum=TARGET_SPANS["bathroom"])
            elif "bedroom" in kind:
                room["preferred_location"] = "back"
            elif kind in {"living_room", "dining_room"}:
                room["preferred_location"] = "front"
        connections = constraints.get("connections", []) + [
            pair for pair in requirements["connection_preferences"] if "bathroom" not in pair
        ]
        try:
            design = self.generate_layout({**requirements, "layout_strategy": "central", "rooms": rooms,
                                           "connection_preferences": connections})
        except ValueError:
            return None
        design, report = validate_and_repair_design(design, generated_furniture=True)
        if report["critical_errors"]:
            return None
        floor = design["floors"][0]
        full_baths = {item["room_id"] for item in floor["furniture"] if item.get("category") == "shower"}
        if not {room["id"] for room in floor["rooms"] if room["type"] == "bathroom"} <= full_baths:
            return None
        return design

    def _solve_inferred_home(self, requirements: Dict[str, Any], *, fixed_plot: bool) -> Dict[str, Any]:
        """Fit a complete starter home when the brief leaves its room list open."""
        types = {
            self._classify_room_type(str(room.get("type", room.get("name", ""))))
            for room in requirements["rooms"] if isinstance(room, dict)
        }
        if {"living_room", "kitchen", "bathroom"} <= types and any("bedroom" in kind for kind in types):
            try:
                design = self.generate_layout(requirements)
                if all(any(r["type"] not in {"hallway", "stair_lobby", "corridor"} for r in floor["rooms"])
                       for floor in design["floors"]):
                    return design
            except ValueError:
                # The provider's suggested inventory can exceed the footprint.
                # Fall back only when the user left the room program open.
                pass

        levels = requirements["floors"]
        if not fixed_plot:
            # Discard a failed provider estimate only when the user supplied no site.
            requirements = {**requirements, "plot": {"width": 14.0, "depth": 16.0}}
        def program(beds_downstairs, beds_upstairs, *, separate_dining=False, shared=True):
            rooms = []
            bedroom_number = 0
            for level in range(levels):
                def add(kind, name, **options):
                    rooms.append({"type": kind, "name": name, "floor": level, "strict_floor": True, **options})

                if level == 0:
                    add("living_room", "Living Room" if separate_dining else "Living / Dining")
                    add("kitchen", "Kitchen")
                    if separate_dining:
                        add("dining_room", "Dining Room")
                for _ in range(beds_upstairs if level else beds_downstairs):
                    bedroom_number += 1
                    add("bedroom", f"Bedroom {bedroom_number}")
                if not shared:
                    add("bathroom", "Bathroom")
                elif level or levels == 1 or separate_dining:
                    add("bathroom", "Shared Bathroom", access="shared")
            return rooms

        if levels == 1:
            programs = [
                program(2, 0),
                program(1, 0),
                # A one-bedroom home can also use a bathroom off its bedroom.
                program(1, 0, shared=False),
            ]
        else:
            programs = [program(1, 1), program(0, 1)]
            if requirements["stair_placement"] != "integrated":
                programs.insert(0, program(0, 2, separate_dining=True))
        for attempt, rooms in enumerate(programs, start=1):
            try:
                return self.generate_layout({**requirements, "rooms": rooms, "strict_room_program": True})
            except ValueError:
                if attempt == len(programs):
                    raise

    def solve_or_refine_design(
        self,
        design_data: Dict[str, Any],
        prompt: str = "",
        constraints_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Takes raw Gemini design output (with arbitrary/missing coordinates) and
        produces a mathematically validated, contiguous architectural CAD model.
        """
        from utils.gemini_layout import infer_layout_constraints
        from utils.upper_floor_projection import projection_from_prompt

        from utils.frontage import requested_frontage
        constraints = infer_layout_constraints(prompt)
        if constraints_override:
            # Structured callers (notably Home Wizard) are authoritative for
            # exact geometry and inventory. Keep inferred prose fields only as
            # fallbacks for values the structured payload did not provide.
            constraints.update(copy.deepcopy(constraints_override))

        # Extract plot dimensions or use standard architectural envelope
        plot_info = design_data.get("site", {}).get("plot", {})
        house_info = design_data.get("house", {})
        requested_plot = constraints.get("plot") if isinstance(constraints.get("plot"), dict) else {}
        pw = float(requested_plot.get("width") or plot_info.get("width") or house_info.get("width") or 14.0)
        pd = float(requested_plot.get("depth") or plot_info.get("depth") or house_info.get("length") or 18.0)

        # A floor count stated by the user must override Gemini's normalized
        # default (usually 1). Otherwise "make it three floors" is silently
        # discarded before the deterministic layout engine sees it.
        if constraints.get("floors_explicit"):
            floors_cnt = int(constraints.get("floors_count", 1))
        else:
            floors_cnt = int(house_info.get("floors") or (len(design_data.get("floors", [])) or constraints.get("floors_count", 1)))

        # Build room requirement list
        raw_rooms = design_data.get("rooms", [])
        strict_room_program = bool(
            constraints.get("replace_room_program")
            and constraints.get("room_counts")
        )
        if constraints.get("requested_rooms"):
            raw_rooms = copy.deepcopy(constraints["requested_rooms"])
            strict_room_program = True
        elif strict_room_program:
            raw_rooms = self._rooms_for_explicit_program(raw_rooms, constraints)
        explicit_bedroom_bath = any(
            "bathroom" in pair and any("bedroom" in kind for kind in pair)
            for pair in constraints.get("connections", [])
        )
        if not (
            requested_plot or constraints.get("attached_baths") or explicit_bedroom_bath
            or constraints.get("requested_rooms") or constraints.get("single_room")
        ):
            raw_rooms = copy.deepcopy(raw_rooms)
            for room in raw_rooms:
                if not isinstance(room, dict):
                    continue
                room.pop("ensuite_id", None)
                room_type = self._classify_room_type(str(room.get("type", "")))
                if room_type in {"bathroom", "master_bathroom"}:
                    room.pop("ensuite_for_room_id", None)
                    room.update(type="bathroom", access="shared")
                    if room_type == "master_bathroom" or "ensuite" in str(room.get("name", "")).lower():
                        room["name"] = "Shared Bathroom"
        style = constraints.get("style") or constraints.get("preferred_style") or design_data.get("style") or house_info.get("style") or "modern"
        concept = design_data.get("architecture")
        concept = concept if isinstance(concept, dict) else {}
        adjacency = concept.get("adjacency_preferences")
        adjacency = adjacency if isinstance(adjacency, list) else []
        strategy = constraints.get("layout_strategy") or concept.get("layout_strategy")
        roof = constraints.get("roof_type") or concept.get("roof_type")

        requirements = {
            "frontage": requested_frontage(prompt, constraints),
            "parking": bool((constraints.get("features") or {}).get("car_parking")),
            "project_name": design_data.get("project_name", "ArchiGen Residential Home"),
            "style": style,
            "orientation": constraints.get("orientation") or design_data.get("site", {}).get("road", {}).get("side", "south"),
            "plot": {"width": pw, "depth": pd},
            "floors": floors_cnt,
            "rooms": raw_rooms if raw_rooms else [],
            "connection_preferences": constraints.get("connections", []) + [
                pair for pair in adjacency if isinstance(pair, list) and len(pair) == 2 and all(isinstance(item, str) for item in pair)
                and "garage" not in pair
            ],
            "open_plan": constraints.get("open_plan", False),
            "room_dimensions": constraints.get("room_dimensions", []),
            "strict_room_program": strict_room_program,
            "strict_floor_program": bool(constraints.get("floor_room_counts")),
            "stair_placement": constraints.get("stair_placement", "auto"),
            "stair_type": constraints.get("stair_type", "u_shaped"),
            "compact_layout": bool(constraints.get("compact_layout")) and strategy in (None, "open_plan") and not constraints.get("attached_baths") and constraints.get("source") not in {"home_wizard", "structured_prompt"},
            "layout_strategy": strategy,
            "upper_projection": projection_from_prompt(prompt) or projection_from_prompt(constraints.get("special_requirements")),
            "reference_design": constraints.get("reference_design"),
            "roof_type": roof if roof in ("flat", "parapet", "gable", "hip", "shed") else None,
            "setbacks": copy.deepcopy(constraints.get("setbacks") or {}),
            "max_coverage": constraints.get("max_coverage"),
        }

        # If rooms list was empty, populate from constraints
        if not requirements["rooms"]:
            for rtype, count in constraints.get("room_counts", {}).items():
                for _ in range(count):
                    requirements["rooms"].append({"type": rtype, "name": rtype.replace("_", " ").title()})

        # Fit full shared bathrooms around the private zone on an ordinary
        # single-storey brief before allowing compact fixture layouts.
        solved_doc = None
        if (floors_cnt == 1 and strict_room_program and not requirements["room_dimensions"]
                and not constraints.get("attached_baths") and not explicit_bedroom_bath
                and constraints.get("source") not in {"home_wizard", "structured_prompt"}):
            solved_doc = self._try_full_bathroom_plan(requirements, constraints)
        if (solved_doc is None and constraints.get("infer_home_program") and not strict_room_program
                and not constraints.get("room_counts") and not requirements["room_dimensions"]
                and 1 <= floors_cnt <= 4
                and constraints.get("source") not in {"home_wizard", "structured_prompt"}
                and not constraints.get("reference_design")):
            solved_doc = self._solve_inferred_home(requirements, fixed_plot=bool(requested_plot))
        elif solved_doc is None:
            solved_doc = self.generate_layout(requirements)

        # Preserve non-geometric wizard selections as canonical design
        # metadata. Renderers may adopt these fields incrementally, while the
        # saved version always reflects exactly what the user selected.
        if constraints.get("source") in {"home_wizard", "structured_prompt"}:
            preferences = copy.deepcopy(constraints.get("design_preferences") or {})
            features = copy.deepcopy(constraints.get("features") or {})
            features["boundary_wall"] = bool(requirements["frontage"]["sides"])
            features["entrance_gate"] = requirements["frontage"]["gate"] != "none"
            solved_doc["design_preferences"] = preferences
            solved_doc["features"] = features
            solved_doc["feature_configs"] = copy.deepcopy(constraints.get("feature_configs") or {})
            solved_doc["special_requirements"] = constraints.get("special_requirements", "")
            solved_doc["project"]["building_type"] = constraints.get("building_type", "house")
            solved_doc["site"]["road_access"] = constraints.get("road_access", "front")
            solved_doc["site"]["max_coverage"] = constraints.get("max_coverage")

            exterior = solved_doc.setdefault("exterior", {})
            ground_rooms = (solved_doc.get("floors") or [{}])[0].get("rooms", [])
            has_garage = any(room.get("type") == "garage" for room in ground_rooms)
            exterior.setdefault("driveway", {})["enabled"] = bool(features.get("car_parking")) or has_garage
            exterior.setdefault("landscape", {})["front_garden"] = bool(features.get("front_garden"))
            exterior["exterior_lighting"] = bool(features.get("exterior_lighting"))
            solved_doc.setdefault("roof", {})["solar_panels"] = bool(features.get("solar_panels"))
            solved_doc["roof"]["rooftop_terrace"] = bool(features.get("rooftop_terrace"))

        # Merge custom PBR materials from Gemini where matching
        gemini_rooms_by_type = {}
        for gr in raw_rooms:
            gt = str(gr.get("type", "")).lower()
            if gt not in gemini_rooms_by_type:
                gemini_rooms_by_type[gt] = gr

        for fl in solved_doc.get("floors", []):
            for r in fl.get("rooms", []):
                rt = str(r.get("type", "")).lower()
                matching_gr = gemini_rooms_by_type.get(rt)
                if matching_gr and "materials" in matching_gr:
                    r["materials"] = matching_gr["materials"]
                if matching_gr and "pbr_material" in matching_gr:
                    r["pbr_material"] = matching_gr["pbr_material"]

        return solved_doc
