"""Prompt interpretation and generation instructions for architectural requests."""

import re
from typing import Any
from utils.architectural_concepts import infer_concept, infer_style

from utils.floor_room_program import (
    ROOM_TOKEN,
    aggregate_floor_room_counts,
    parse_floor_attached_bath_counts,
    parse_floor_room_counts,
)

_STAIR = r"(?:staircases?|stairways?|stairs?)\b"
_STAIR_HOST = (
    r"(?:living(?:\s+(?:room|area|space))?|dining(?:\s+(?:room|area|space))?"
    r"|circulation(?:\s+(?:area|space|zone))?|family\s+lounge|lounge|foyer|entryway|hallway|corridor|hall"
    r"|shared\s+(?:area|space))\b"
)
_STAIR_HOST_LOCATION = re.compile(
    rf"\b{_STAIR}\s+(?:(?:placement\s+)?(?:should\s+be\s+|is\s+|are\s+)?"
    rf"(?:(?:integrated|placed|located)\s+)?)?(?:into|in|inside|within)\s+"
    rf"(?:an?\s+|the\s+)?(?:existing\s+)?{_STAIR_HOST}"
    rf"(?:(?:\s*,\s*(?:or\s+|and\s+)?|\s+or\s+|\s+and\s+)(?:an?\s+|the\s+)?{_STAIR_HOST})*",
    re.IGNORECASE,
)


def infer_layout_constraints(prompt: str) -> dict[str, Any]:
    """Infer room counts, attached bathrooms, and layout constraints from the prompt."""
    # Only the current user instruction is authoritative.  Generation prompts
    # may also contain a serialized previous design; parsing that JSON used to
    # re-introduce rooms that the user had explicitly removed.
    prompt_text = str(prompt or "").split("[DESIGN SPECIFICATION]", 1)[0]
    prompt_text = prompt_text.split("Current design JSON:", 1)[0]
    prompt_lower = prompt_text.lower().strip()
    # A stair host is a placement option. Keep it out of the room inventory
    # while retaining the original text for the staircase and site rules.
    room_program_text = _STAIR_HOST_LOCATION.sub(" ", prompt_text)
    room_program_text = re.sub(
        r"\b(?:do not|don['’]t|never)\s+(?:add|create|include|build)\s+[^.!?;\n]*?(?=\bbut\b|[.!?;\n]|$)",
        "", room_program_text, flags=re.I,
    )
    room_program_lower = room_program_text.lower()
    constraints: dict[str, Any] = {
        "room_counts": {},
        "attached_baths": 0,
        "connections": [],
        "preferred_style": None,
        "single_room": False,
        "open_plan": False,
        "replace_room_program": False,
        "main_gate": False,
        "bedroom_type": "bedroom",
        "floors_explicit": False,
        "floor_room_counts": {},
    }

    # Word to digit mapping
    num_map = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "6": 6}

    # Detect architectural style
    style_aliases = {
        "modern": "modern", "minimalist": "minimalist", "minimal": "minimalist",
        "contemporary": "contemporary", "classic": "classic", "industrial": "industrial",
        "biophilic": "biophilic", "coastal": "coastal", "scandinavian": "scandinavian",
        "mediterranean": "mediterranean", "cozy": "cozy",
    }
    for style in sorted(style_aliases, key=len, reverse=True):
        if style in prompt_lower:
            constraints["preferred_style"] = style_aliases[style]
            break
    constraints["preferred_style"] = infer_style(prompt_text) or constraints["preferred_style"]
    constraints["layout_strategy"] = infer_concept(prompt_text)
    roof = re.search(r"\b(flat|parapet|gable|hip|shed)[ -](?:shaped[ -])?roof\b", prompt_lower)
    if roof:
        constraints["roof_type"] = roof[1]

    # Plot dimensions and the entrance direction are hard constraints even in
    # ordinary prose. Gemini's response may omit them or supply its defaults.
    area_quantity = (
        r"[\d,]+(?:\.\d+)?\s*"
        r"(?:sq\.?\s*(?:ft|feet|m|metres|meters)\b|square\s+(?:feet|foot|metres|meters)\b|ft²|m²|sq\.?(?=\s+plot\b))"
    )
    constraints["plot_area_only"] = bool(re.search(
        rf"\b(?:plot|site|lot)(?:\s+(?:size|area))?\s*(?:(?:of|is)\s*|:\s*)?{area_quantity}"
        rf"|\b{area_quantity}\s+(?:[a-z]+-facing\s+)?(?:plot|site|lot)\b",
        prompt_lower,
    ))
    dimensions_text = prompt_lower.replace("`", "").replace("*", "")
    dimension_pattern = re.compile(
        r"(?P<width>\d+(?:\.\d+)?)\s*(?P<first_unit>ft|feet|foot|m|meters?|metres?)?\s*"
        r"(?:(?P<wide>wide|width)\s*)?"
        r"[x\u00d7]\s*(?P<depth>\d+(?:\.\d+)?)\s*"
        r"(?P<unit>ft|feet|foot|meters?|metres?|m)\b(?:\s+(?P<deep>deep|depth|long)\b)?",
        re.IGNORECASE,
    )
    room_name = r"(master bedroom|guest bedroom|master bathroom|bedroom|bathroom|powder room|living room|dining room|kitchen|home office|laundry)"
    for plot_match in dimension_pattern.finditer(dimensions_text):
        prefix = dimensions_text[max(0, plot_match.start() - 80):plot_match.start()]
        suffix = dimensions_text[plot_match.end():plot_match.end() + 50]
        plot_before = re.search(
            r"\b(?:plot|site|lot)(?:\s+(?:size|dimensions|area))?\s*(?:(?:is|of|measures)\s*|[:=]\s*)?$",
            prefix,
        )
        plot_after = re.match(
            r"\s*(?:rectangular\s+)?(?:(?:north|south|east|west)[ -]facing\s+)?(?:plot|site|lot)\b",
            suffix,
        )
        named_room = (re.search(r"\b"+room_name+r"\s*(?:(?:measures|should be|of|is)\s*|[:=]\s*|\(\s*)?$", prefix)
                      or re.match(r"\s*"+room_name+r"\b", suffix))
        labeled_site_dimensions = (
            constraints["plot_area_only"] and not named_room
            and plot_match.group("wide") and plot_match.group("deep")
        )
        factor = 0.3048 if plot_match.group("unit") in {"ft", "feet", "foot"} else 1.0
        first_unit = plot_match.group("first_unit")
        first_factor = (0.3048 if first_unit in {"ft", "feet", "foot"} else 1.0) if first_unit else factor
        width = float(plot_match.group("width")) * first_factor
        depth = float(plot_match.group("depth")) * factor
        if width <= 0 or depth <= 0:
            continue
        if plot_before or plot_after or labeled_site_dimensions:
            constraints["plot"] = {"width": round(width, 3), "depth": round(depth, 3)}
            constraints["plot_area_only"] = False
            continue
        if named_room:
            kind = named_room[1].replace(" ", "_").replace("guest_bedroom", "bedroom")
            constraints.setdefault("room_dimensions", []).append((kind, round(width, 2), round(depth, 2)))

    orientation_patterns = (
        r"\b(?:entrance|entry|front|plot|home|house)\s+(?:(?:is|must\s+be|should\s+be)\s+)?(?:faces?|facing)\s+(north|south|east|west)\b",
        r"\b(north|south|east|west)[ -]facing\s+(?:entrance|entry|front|plot|home|house|road)\b",
        r"\b(?:entrance|entry)\s+(?:on|at|to)\s+(?:the\s+)?(north|south|east|west)\b",
    )
    for pattern in orientation_patterns:
        orientation_match = re.search(pattern, prompt_lower)
        if orientation_match:
            constraints["orientation"] = orientation_match.group(1)
            break

    # Extract bedrooms / general rooms
    constraints["compact_layout"] = bool(re.search(r"\bcompact\b", prompt_lower))
    bed_match = re.search(
        r"\b(one|two|three|four|five|six|\d+)\s*[- ]?(?:(master|guest)\s+)?(bedroom|bedrom|bed|br|room)s?\b",
        room_program_lower,
    )
    if bed_match:
        val = bed_match.group(1)
        count = num_map.get(val, int(val) if val.isdigit() else 1)
        constraints["room_counts"]["bedroom"] = count
        if bed_match.group(2):
            constraints["bedroom_type"] = (
                "master_bedroom" if bed_match.group(2) == "master" else "guest_room"
            )

    # Extract bathrooms / washrooms
    bath_match = re.search(r"\b(one|two|three|four|five|six|\d+)\s*[- ]?(attached\s+)?(washroom|washrom|bathroom|bath|toilet|wash\s*room)s?\b", room_program_lower)
    if bath_match:
        val = bath_match.group(1)
        count = num_map.get(val, int(val) if val.isdigit() else 1)
        constraints["room_counts"]["bathroom"] = count
        if bath_match.group(2):
            constraints["attached_baths"] = count

    # Attachment is opt-in. Merely mentioning a bedroom and bathroom must not
    # silently turn the shared bathroom into an ensuite.
    attachment_text = re.sub(r"\ben[ -]?suites?\s+(?:omitted|excluded)\b", "", room_program_lower)
    if re.search(r"\b(?:attached\s+(?:bathroom|bath|washroom|toilet)|en[ -]?suite)\b", attachment_text):
        constraints["attached_baths"] = max(
            1,
            constraints["room_counts"].get("bathroom", 1),
        )

    # Kitchen (including common typos like kichten, kitchn)
    if any(kw in room_program_lower for kw in ["kitchen", "kichten", "kitchn", "kitch"]):
        k_match = re.search(r"\b(one|two|\d+)\s*(?:kitchen|kichten|kitchn|kitch)s?\b", room_program_lower)
        constraints["room_counts"]["kitchen"] = num_map.get(k_match.group(1), 1) if k_match else 1

    # Living room / lounge
    if re.search(r"\b(?:living|lounge|hall|sitting)\b", room_program_lower):
        constraints["room_counts"]["living_room"] = 1

    # Dining room
    dining_program = re.sub(r"\([^()]*\bcombined\b[^()]*\)", "", room_program_lower)
    dining_program = re.sub(
        r"\b(?:no\s+|without\s+)"
        r"(?:(?:a|any|separate|extra)\s+)*dining(?:\s+(?:rooms?|areas?))?\b",
        "", dining_program,
    )
    if re.search(r"\b(?:dining|dinner)\b", dining_program):
        constraints["room_counts"]["dining_room"] = 1

    # Garage / Carport / Parking
    if any(kw in room_program_lower for kw in ["garage", "carport", "parking", "car porch"]):
        constraints["room_counts"]["garage"] = 1

    constraints["main_gate"] = bool(
        re.search(r"\b(?:main|entrance|entry|front)\s+gate\b", prompt_lower)
        or re.search(r"\bgated\s+entrance\b", prompt_lower)
    )

    # Home Office / Study
    if any(kw in room_program_lower for kw in ["office", "study", "workspace", "library"]):
        constraints["room_counts"]["home_office"] = 1

    # Detect open plan
    if any(kw in room_program_lower for kw in ["loft", "open living", "open kitchen", "open-plan", "open plan"]):
        constraints["open_plan"] = True

    # Preserve explicit circulation edits during regeneration. Normalize common
    # phrasings into unordered room-type pairs for the deterministic door solver.
    room_aliases = {
        "bedroom": "bedroom", "bed room": "bedroom", "master bedroom": "master_bedroom",
        "bathroom": "bathroom", "bath room": "bathroom", "washroom": "bathroom",
        "kitchen": "kitchen", "living room": "living_room", "living": "living_room",
        "lounge": "living_room", "dining room": "dining_room", "dining": "dining_room",
        "corridor": "corridor", "hallway": "corridor", "foyer": "foyer", "garage": "garage",
    }
    alias_pattern = "|".join(sorted((re.escape(value) for value in room_aliases), key=len, reverse=True))
    connection_patterns = (
        rf"\b({alias_pattern})\b[^.;]*?\b(?:door|connected|connect|access|opens?)\b[^.;]*?\b(?:to|with|between|into|and)\b[^.;]*?\b({alias_pattern})\b",
        rf"\bdoor\b[^.;]*?\bbetween\b[^.;]*?\b({alias_pattern})\b[^.;]*?\b(?:and|with)\b[^.;]*?\b({alias_pattern})\b",
    )
    connections = []
    for pattern in connection_patterns:
        for match in re.finditer(pattern, prompt_lower):
            first = room_aliases.get(match.group(1), match.group(1).replace(" ", "_"))
            second = room_aliases.get(match.group(2), match.group(2).replace(" ", "_"))
            if first != second and [first, second] not in connections and [second, first] not in connections:
                connections.append([first, second])
    if constraints["attached_baths"] > 0 and not any(
        "bathroom" in pair and any("bedroom" in value for value in pair) for pair in connections
    ):
        connections.append(["bedroom", "bathroom"])
    constraints["connections"] = connections

    floor_room_counts = parse_floor_room_counts(room_program_text)
    if floor_room_counts:
        constraints["floor_room_counts"] = floor_room_counts
        constraints["room_counts"].update(aggregate_floor_room_counts(floor_room_counts))
        floor_attached_baths = parse_floor_attached_bath_counts(room_program_text)
        if floor_attached_baths:
            constraints["floor_attached_baths"] = floor_attached_baths
            constraints["attached_baths"] = sum(floor_attached_baths.values())
            requested_rooms = []
            ordinals: dict[str, int] = {}
            assigned_totals: dict[str, int] = {}
            for level, counts in sorted(floor_room_counts.items()):
                floor_rooms = []
                for room_type, count in counts.items():
                    assigned_totals[room_type] = assigned_totals.get(room_type, 0) + count
                    for _ in range(count):
                        ordinals[room_type] = ordinals.get(room_type, 0) + 1
                        ordinal = ordinals[room_type]
                        room = {
                            "id": f"requested_{room_type}_f{level}_{ordinal:02d}",
                            "type": room_type,
                            "name": f"{room_type.replace('_', ' ').title()} {ordinal}",
                            "floor": level,
                            "strict_floor": True,
                        }
                        if room_type == "bathroom":
                            room["access"] = "shared"
                        floor_rooms.append(room)
                bedrooms = [room for room in floor_rooms if room["type"] in {"bedroom", "master_bedroom"}]
                bathrooms = [room for room in floor_rooms if room["type"] == "bathroom"]
                for bedroom, bathroom in list(zip(bedrooms, bathrooms))[:floor_attached_baths.get(level, 0)]:
                    bedroom["ensuite_id"] = bathroom["id"]
                    bathroom["ensuite_for_room_id"] = bedroom["id"]
                    bathroom["access"] = "ensuite_only"
                requested_rooms.extend(floor_rooms)
            # A floor list does not consume requirements stated elsewhere, such
            # as "Include a garage." Leave those rooms unassigned so the normal
            # floor allocator can zone them without changing explicit floors.
            for room_type, count in constraints["room_counts"].items():
                remaining = max(0, count - assigned_totals.get(room_type, 0))
                for _ in range(remaining):
                    ordinals[room_type] = ordinals.get(room_type, 0) + 1
                    ordinal = ordinals[room_type]
                    room = {
                        "id": f"requested_{room_type}_{ordinal:02d}",
                        "type": room_type,
                        "name": f"{room_type.replace('_', ' ').title()} {ordinal}",
                    }
                    if room_type == "bathroom":
                        room["access"] = "shared"
                    requested_rooms.append(room)
            constraints["requested_rooms"] = requested_rooms
            # Private bathrooms now have exact owner IDs. A generic type-level
            # bedroom/bathroom edge would also apply to shared baths on other
            # floors, giving them an unintended bedroom door.
            constraints["connections"] = [
                pair for pair in constraints["connections"]
                if not (
                    "bathroom" in pair
                    and any("bedroom" in room_type for room_type in pair)
                )
            ]

    # Multi-floor / Story detection
    floor_match = re.search(
        r"\b(single|one|two|three|four|\d+)\s*[- ]?(?:stor(?:y|eys?|ies)|floors?|levels?)\b(?!\s+plans?\b)",
        prompt_lower,
    )
    if floor_match:
        fval = floor_match.group(1)
        constraints["floors_count"] = num_map.get(fval, int(fval) if fval.isdigit() else 1)
        constraints["floors_explicit"] = True
    elif re.search(r"\bground(?:[- ]floor)?[- ]only\b", prompt_lower):
        constraints["floors_count"] = 1
        constraints["floors_explicit"] = True
    elif any(kw in prompt_lower for kw in ["duplex", "double story", "double storey", "two-story", "two story"]):
        constraints["floors_count"] = 2
        constraints["floors_explicit"] = True
    elif floor_room_counts:
        constraints["floors_count"] = max(floor_room_counts) + 1
        constraints["floors_explicit"] = True
    else:
        total_rooms_hint = sum(constraints["room_counts"].values())
        constraints["floors_count"] = 2 if total_rooms_hint >= 6 else 1
    if floor_room_counts:
        constraints["floors_count"] = max(constraints["floors_count"], max(floor_room_counts) + 1)

    # Detect single room intent: STRICTLY when exactly 1 room category is requested and no secondary spaces
    total_distinct_rooms = sum(constraints["room_counts"].values())
    has_bathroom_mention = any(kw in room_program_lower for kw in ["bathroom", "washroom", "toilet", "bath", "wash room", "powder"])
    has_room_mention = any(kw in room_program_lower for kw in ["bedroom", "bed room", "room", "living", "kitchen", "studio", "hall"])
    has_multi_kw = sum(1 for kw in ["bedroom", "kitchen", "living", "bathroom", "washroom", "dining", "office", "garage", "room"] if kw in room_program_lower) > 1
    has_conjunction = any(w in prompt_lower for w in [" and ", " & ", " with ", " plus ", ",", "along with"])

    # If both bedroom/room and bathroom are in the prompt, it is definitely a multi-room layout
    if has_room_mention and has_bathroom_mention:
        constraints["single_room"] = False
        constraints["room_counts"].setdefault("bedroom", 1)
        constraints["room_counts"].setdefault("bathroom", 1)
    elif total_distinct_rooms == 1 and not has_multi_kw and not has_conjunction:
        single_room_keywords = [
            "single room", "one room", "1 room", "just a room", "only a room",
            "single bedroom", "studio apartment", "master bedroom", "luxury bedroom",
            "a bedroom", "a kitchen", "a living room", "just bedroom", "only bedroom", "just 1 room"
        ]
        if any(kw in prompt_lower for kw in single_room_keywords):
            constraints["single_room"] = True
    elif total_distinct_rooms == 0:
        # Fallback keyword check if no explicit counts matched
        single_room_keywords = [
            "single room", "one room", "1 room", "just a room", "only a room",
            "single bedroom", "studio apartment", "a bedroom", "just bedroom", "only bedroom"
        ]
        if any(kw in prompt_lower for kw in single_room_keywords) and not has_bathroom_mention and not has_conjunction:
            constraints["single_room"] = True
            constraints["room_counts"]["bedroom"] = 1

    # A complete design request replaces the previous room program.  Small
    # refinement instructions (remove a window, connect two rooms, etc.) do not.
    design_action = bool(re.search(
        r"\b(?:create|design|generate|build|plan|draw|give me|i want|i need)\b",
        prompt_lower,
    ))
    complete_home_noun = bool(re.search(
        r"\b(?:house|home|villa|apartment|flat|floor\s*plan|layout)\b",
        prompt_lower,
    ))
    constraints["replace_room_program"] = bool(
        floor_room_counts
        or
        constraints["single_room"]
        or (
            constraints["room_counts"]
            and design_action
            and (len(constraints["room_counts"]) >= 2 or complete_home_noun)
        )
    )

    stair = _STAIR
    single_flight = r"(?:single[ -]flight|single|straight(?:\s+run)?)"
    double_flight = r"(?:double[ -]flight|two[ -]flight|double|u[ -]shaped|switchback|dog[ -]leg(?:ged)?)"
    flight = rf"(?:{single_flight}|{double_flight}|l[ -]shaped)"
    placement_label = rf"{stair}\s*(?:zone|lobby|placement)?\s*(?:preference)?\s*[:=]\s*"
    # Detect an explicit integrated request before dedicated/separate words.
    # Prompts commonly say "integrate ..." followed by "do not create a
    # separate stair room"; the latter is a negation, not a dedicated request.
    if _STAIR_HOST_LOCATION.search(prompt_text) or re.search(
        rf"\bintegrat(?:ed?|ing)\s+(?:the\s+)?(?:{flight}\s+)?{stair}|\b{placement_label}integrated\b"
        rf"|\b{stair}\s+(?:(?:should\s+be|are)\s+)?(?:inside|within|integrated\s+into)\b",
        prompt_lower,
    ):
        constraints["stair_placement"] = "integrated"
    elif re.search(
        rf"\b(?:dedicated|separate|enclosed)\s+(?:{flight}\s+)?{stair}|\b{placement_label}dedicated\b",
        prompt_lower,
    ):
        constraints["stair_placement"] = "dedicated"

    if (constraints.get("stair_placement") == "integrated" and constraints["floors_count"] == 2
            and not constraints["room_counts"] and design_action
            and not re.search(rf"\b(?:{ROOM_TOKEN})\b", room_program_lower)
            and re.search(r"\b(?:home|house|villa|duplex)\b", prompt_lower)):
        constraints["infer_integrated_home_program"] = True

    for kind, term in (("straight", single_flight), ("u_shaped", double_flight), ("l_shaped", r"l[ -]shaped")):
        if re.search(rf"\b{term}\s+{stair}|\b{stair}\s*(?:(?:type|configuration)\s*)?[:=]\s*{term}\b", prompt_lower):
            constraints["stair_type"] = kind
            break

    return constraints


def build_generation_prompt(user_prompt: str, style: str = "modern", base_design: dict[str, Any] | None = None) -> str:
    """Create a tightly constrained generation prompt from the user request."""
    constraints = infer_layout_constraints(user_prompt)
    hints = []

    room_counts = constraints["room_counts"]
    if constraints["single_room"]:
        hints.append("Generate EXACTLY ONE SINGLE ROOM centered at x: 0, z: 0 with 4-6 furniture items from the asset catalog, 1 exterior main entrance door on the front perimeter wall, and 2 exterior windows.")
    else:
        hints.append(
            "Shared bathrooms must have direct access from common circulation without crossing a bedroom. "
            "Only include private ensuites when requested and assign each to its intended bedroom."
        )
        parts = []
        if room_counts.get("bedroom"):
            bedroom_label = constraints.get("bedroom_type", "bedroom").replace("_", " ").title()
            parts.append(f"{room_counts['bedroom']} {bedroom_label}(s)")
        if room_counts.get("bathroom"):
            attached_note = f" ({constraints['attached_baths']} attached to bedroom)" if constraints["attached_baths"] > 0 else ""
            parts.append(f"{room_counts['bathroom']} Bathroom(s){attached_note}")
        if room_counts.get("kitchen"):
            parts.append(f"{room_counts['kitchen']} Kitchen")
        if room_counts.get("living_room"):
            parts.append("1 Living Room")
        if room_counts.get("dining_room"):
            parts.append("1 Dining Room")
        if room_counts.get("home_office"):
            parts.append("1 Home Office")
        if room_counts.get("garage"):
            parts.append("1 Garage")

        if parts:
            hints.append(f"Required rooms: {', '.join(parts)}.")
            if constraints["replace_room_program"]:
                hints.append("EXACT ROOM PROGRAM: Use exactly the requested room categories and counts. Bedroom, master bedroom, and guest bedroom all count toward the same total bedroom count. Do not add unrequested rooms.")
            if constraints["attached_baths"] > 0:
                hints.append("CRITICAL: Position each attached bathroom directly adjacent to its bedroom with a connecting door between them on their shared partition wall.")
            hints.append("Connect occupied rooms through shared walls or circulation. Keep intentional courts, setbacks and balconies open. Place the main entrance on the road-facing side and windows on exposed walls.")

        if constraints.get("floor_room_counts"):
            floor_labels = {0: "ground floor", 1: "first floor", 2: "second floor", 3: "third floor"}
            assignments = []
            for level, counts in sorted(constraints["floor_room_counts"].items()):
                rooms = ", ".join(f"{count} {room_type.replace('_', ' ')}" for room_type, count in counts.items())
                assignments.append(f"{floor_labels.get(level, f'floor {level}')}: {rooms}")
            hints.append("STRICT PER-FLOOR PROGRAM: " + "; ".join(assignments) + ". Do not move these rooms to another floor.")

    if constraints["main_gate"]:
        hints.append("Include a visible vehicle entrance gate on the front plot boundary aligned with the driveway or car parking entrance.")

    if constraints["open_plan"]:
        hints.append("Open-plan layout connecting living, dining, and kitchen zones.")

    if constraints.get("stair_placement") == "integrated":
        hints.append("Integrate the stairs into shared living or circulation on each floor. Do not create a dedicated stair room or add rooms just because they were mentioned as possible stair locations.")
        if constraints.get("infer_integrated_home_program"):
            hints.append("Plan a complete home with a living area, kitchen, bedrooms and a shared bathroom. For a compact plot, combine living and dining and use an upstairs hall that also serves the bedrooms.")

    style_hint = constraints["preferred_style"] or (style if style != "modern" else None)
    hints.append(f"Use the selected architectural style {style_hint}." if style_hint else "Infer a style from the brief and site.")
    if constraints["layout_strategy"]:
        hints.append(f"Use the requested layout strategy {constraints['layout_strategy']}.")

    if base_design:
        hints.append("Preserve the original room layout and style unless explicit modifications were requested. Modify only what the user asked to change.")

    hint_str = " ".join(hints)
    return f"{user_prompt}\n\n[DESIGN SPECIFICATION]: {hint_str}\nReturn ONLY the completed JSON design object."


def validate_architectural_prompt(
    prompt: str, *, allow_refinement: bool = False
) -> tuple[bool, str | None]:
    """Require physical design content before starting architectural generation.

    Generic style/size edits need an existing design as their context. Greetings
    may accompany a real design request, but cannot authorize generation alone.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        return False, "Please enter a non-empty architectural design request."

    text = re.sub(r"\s+", " ", prompt.casefold().replace("_", " ")).strip()
    error = (
        "Please describe a house, room, or architectural change to design "
        "(for example, 'A 3-bedroom house with a kitchen and living room')."
    )

    # A physical noun in an unrelated task is not a request to design that space.
    if re.search(
        r"\b(?:write|tell|compose|sing|give\s+me)\b[^.!?;]{0,60}"
        r"\b(?:poems?|jokes?|songs?|lyrics|stories|story|recipes?)\b"
        r"|\b(?:write|debug|run|build|create|generate)\b[^.!?;]{0,60}"
        r"\b(?:code|scripts?|programs?|sql\s+quer(?:y|ies))\b",
        text,
    ):
        return False, error

    # Avoid treating software architecture or house music as physical spaces.
    domain_text = re.sub(
        r"\b(?:software|system|network|computer|cpu|database)\s+architecture\b"
        r"|\bhouse\s+music\b|\bhome\s+page\b|\bchat\s+rooms?\b"
        r"|\bmicrosoft\s+office\b"
        r"|\b(?:install|update|upgrade|activate)\s+(?:microsoft\s+)?windows\b"
        r"|\bwindows\s+(?:os|updates?|10|11)\b",
        "",
        text,
    )
    if re.search(
        r"\b(?:houses?|homes?|buildings?|apartments?|villas?|bungalows?|cottages?|"
        r"duplex(?:es)?|flats?|lofts?|penthouses?|rooms?|bed\s?rooms?|bedroms?|bath\s?rooms?|"
        r"wash\s?rooms?|kitchens?|kichtens?|kitchns?|living\s+areas?|lounges?|"
        r"dining\s+areas?|offices?|garages?|carports?|balcon(?:y|ies)|terraces?|"
        r"gardens?|courtyards?|patios?|porches?|foyers?|hallways?|corridors?|"
        r"stairs?|staircases?|stairways?|roofs?|walls?|doors?|windows?|gates?|entrances?|"
        r"facades?|façades?|elevations?|interiors?|exteriors?|furniture|wardrobes?|"
        r"sofas?|beds?|cabinets?|chairs?|tables?|desks?|shelves|sinks?|toilets?|"
        r"showers?|bathtubs?|couches|couch|armchairs?|recliners?|closets?|cupboards?|"
        r"dressers?|nightstands?|lamps?|refrigerators?|fridges?|ovens?|microwaves?|"
        r"floor\s*plans?|floors?|flooring|setbacks?|"
        r"plots?|storeys?|stories|architectural\s+(?:designs?|plans?|layouts?))\b",
        domain_text,
    ):
        return True, None

    if allow_refinement:
        # These are meaningful only when editing a real, previously saved design.
        styles = (
            r"(?:modern|minimal(?:ist)?|contemporary|classic|industrial|biophilic|"
            r"coastal|scandinavian|mediterranean|cozy)"
        )
        if re.fullmatch(rf"{styles}(?:\s+(?:style|look|aesthetic))?[.!]?", text):
            return True, None
        if re.fullmatch(
            r"(?:please\s+)?(?:use|apply|try|switch(?:\s+the\s+style)?\s+to|"
            r"change(?:\s+(?:it|the\s+style))?\s+to|set(?:\s+it)?\s+to|"
            r"make\s+(?:it|this|that)(?:\s+look)?)\s+(?:a\s+|an\s+)?"
            rf"{styles}(?:\s+(?:style|look|aesthetic))?[.!]?",
            text,
        ):
            return True, None
        appearance_subject = re.search(
            r"\b(?:style|aesthetic|appearance|palette|finishes|materials?|"
            r"colou?rs?|paint|tiles?|frames)\b", text,
        )
        appearance_edit = re.search(
            r"\b(?:use|apply|switch|change|set|make|update|replace|try|"
            r"looks?|feels?|too|not)\b", text,
        )
        if appearance_subject and appearance_edit:
            return True, None
        if re.search(
            r"\b(?:make|change|resize|rotate|move|shift|flip|widen|enlarge|shrink)\s+"
            r"(?:it|this|that|them)\b[^.!?;]*\b(?:bigger|larger|smaller|wider|"
            r"narrower|taller|shorter|deeper|thicker|thinner|higher|lower|longer|"
            r"warmer|luxurious|spacious|left|right|up|down|"
            r"north|south|east|west|degrees?|clockwise|counterclockwise|"
            r"\d+(?:\.\d+)?\s*(?:m|cm|mm|ft|feet|meters?|metres?))\b"
            r"|\b(?:redesign|regenerate|rebuild|recreate)\b[^.!?;]{0,60}\b(?:layout|design)\b"
            r"|\b(?:start\s+over|from\s+scratch|brand[ -]new\s+design)\b",
            text,
        ):
            return True, None
        if re.fullmatch(
            r"(?:please\s+)?(?:rotate|turn|mirror|flip|center|centre|fix|repair)"
            r"(?:\s+(?:it|this|that))?"
            r"(?:\s+(?:horizontally|vertically|clockwise|counterclockwise|"
            r"left|right|\d+(?:\.\d+)?(?:\s+degrees?)?))?[.!]?",
            text,
        ):
            return True, None
        if re.search(
            r"\b(?:increase|decrease|reduce|resize|widen|enlarge|shrink|expand)\b"
            r"[^.!?;]*\b(?:width|depth|height|thickness|\d+(?:\.\d+)?\s*"
            r"(?:m|cm|mm|ft|feet|meters?|metres?))\b",
            text,
        ):
            return True, None

    return False, error
