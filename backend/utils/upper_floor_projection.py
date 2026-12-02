"""Prompt-driven upper-floor projections and their architectural geometry."""

import re

from utils.architectural_concepts import rectangle_cover, room_rect
from utils.architectural_schema_v3 import MIN_ROOM_DIMENSIONS

EDGE = {"south": (1, False), "north": (1, True), "west": (0, False), "east": (0, True)}


def normalize_projection(value, default_side):
    if value is None:
        return {"mode": "none"}
    if not isinstance(value, dict) or value.get("mode") not in {"none", "cantilever", "columns"}:
        raise ValueError("Choose a cantilever or column-supported projection.")
    if value["mode"] == "none":
        return {"mode": "none"}
    intent = dict(value)
    intent["side"] = intent.get("side") or default_side
    if intent["side"] not in EDGE:
        raise ValueError("Choose a plot side for the projection.")
    limit = 2.5 if intent["mode"] == "columns" else 1.25
    reach = intent.get("reach")
    if not isinstance(reach, (int, float)) or not .20 <= reach <= limit:
        raise ValueError(f"This generator supports {intent['mode']} projections from 0.20 to {limit:.2f} m.")
    if "bay" in intent and (not isinstance(intent["bay"], (list, tuple)) or len(intent["bay"]) != 4
                            or not all(isinstance(n, (int, float)) for n in intent["bay"])):
        raise ValueError("The upper-floor projection has an invalid bay boundary.")
    return intent


def projection_from_prompt(prompt):
    text = str(prompt or "").lower().split("[design specification]", 1)[0].split("current design json:", 1)[0]
    keyword = r"cantilever(?:ed|s)?|projecting upper floor|upper[- ]floor (?:projection|overhang)|upper floor (?:projects|overhangs)"
    if re.search(r"\b(?:no|without|avoid|remove)\b[^.!?\n]{0,35}(?:"+keyword+")", text):
        return None
    match = re.search(keyword, text)
    if not match:
        return None
    nearby = text[max(0, match.start()-42):match.end()+62]
    if (match.group().startswith("cantilever")
            and re.match(r"\s+(?:roof|canopy|pergola|sunshade|balcony)\b", text[match.end():])):
        return None
    with_columns = re.search(r"\b(?:on|with|by|using)\s+(?:\w+\s+){0,2}(?:columns?|posts?|pillars?)\b", nearby)
    without_columns = re.search(r"\b(?:no|without)\s+(?:\w+\s+)?(?:columns?|posts?|pillars?)\b", nearby)
    mode = "columns" if with_columns and not without_columns else "cantilever"
    measure = r"(\d+(?:\.\d+)?)\s*[- ]?\s*(meters?|metres?|feet|foot|ft|m)\b"
    distance = (re.search(measure+r"(?:\s+deep)?\s+$", text[:match.start()])
                or re.match(r"(?:\s+\w+){0,3}?\s+"+measure+r"(?!\s*[x×])", text[match.end():]))
    reach = float(distance[1]) * (.3048 if distance[2] in {"ft", "feet", "foot"} else 1) if distance else (
        1.00 if mode == "columns" else .45
    )
    side = re.search(r"\b(north|south|east|west)(?:[- ]facing|\s+(?:side|facade|façade))\b", nearby)
    return {"mode": mode, "reach": round(reach, 2), "side": side[1] if side else None}


def project_upper_floor(ground, upper, projection):
    """Recess a lower facade under an aligned upper bay."""
    axis, high = EDGE[projection["side"]]
    index = axis+2 if high else axis
    reach = projection["reach"]
    outdoor = {"balcony", "terrace", "garden"}
    habitable_upper = [room_rect(r) for r in upper if r["type"] not in outdoor and not r.get("open_air")]
    if not habitable_upper:
        raise ValueError("An upper-floor projection needs an enclosed upper room.")
    edge = (max if high else min)(r[index] for r in habitable_upper)
    cross = 1-axis
    eligible = []
    for room in ground:
        rect = room_rect(room)
        if (room["type"] in outdoor | {"stair_lobby", "hallway", "corridor"} or room.get("locked")
                or abs(rect[index]-edge) > .015):
            continue
        span = room["dimensions"][("width", "depth")[axis]]
        minimum = MIN_ROOM_DIMENSIONS.get(room["type"], (1.5, 1.8))[axis]
        if span-reach < minimum-.005:
            continue
        overlap = max((min(rect[cross+2], up[cross+2])-max(rect[cross], up[cross])
                       for up in habitable_upper if abs(up[index]-edge) <= .015), default=0)
        if overlap >= (1.6 if projection["mode"] == "columns" else 1.05):
            eligible.append((overlap, room))
    if not eligible:
        raise ValueError("The requested projection does not fit an upper bay with a usable room below.")
    _, room = max(eligible, key=lambda pair: pair[0])
    bay = list(room_rect(room))
    bay[axis if high else axis+2] = round(edge-reach if high else edge+reach, 2)
    projection["bay"] = bay
    dim, coordinate, legacy = (("width", "x", "width"), ("depth", "y", "length"))[axis]
    if not high:
        room["position"][coordinate] = round(room["position"][coordinate]+reach, 2)
    room[legacy] = room["dimensions"][dim] = round(room["dimensions"][dim]-reach, 2)


def backed_strips(lower, reach, side):
    """Return regions attached to the lower floor across a full edge."""
    axis, high = EDGE[side]
    strips = []
    for rect in rectangle_cover(lower):
        strip = list(rect)
        strip[axis if high else axis+2] = rect[axis+2 if high else axis]
        strip[axis+2 if high else axis] += reach if high else -reach
        strips.append(tuple(strip))
    return strips


def unsupported_projections(footprint, lower, intent, level):
    projection = rectangle_cover(footprint, lower)
    if intent is None:
        # Saved projects predating opt-in may have a shallow generated overhang.
        strips = [strip for side in EDGE for strip in backed_strips(lower, .65, side)]
    elif level == 1 and intent["mode"] != "none":
        strips = backed_strips(lower, intent["reach"]+.015, intent["side"])
        if bay := intent.get("bay"):
            strips = [(max(rect[0], bay[0]-.015), max(rect[1], bay[1]-.015),
                       min(rect[2], bay[2]+.015), min(rect[3], bay[3]+.015)) for rect in strips]
            strips = [r for r in strips if r[2] > r[0] and r[3] > r[1]]
    else:
        strips = [strip for side in EDGE for strip in backed_strips(lower, .015, side)]
    unsupported = [r for r in rectangle_cover(projection, strips)
                   if r[2]-r[0] > .015 and r[3]-r[1] > .015]
    return projection, unsupported


def column_supports(projections, intent, elevation, slab_thickness, entrance_path):
    """Model two outside posts and a beam beneath each requested bay."""
    axis, high = EDGE[intent["side"]]
    cross = 1-axis
    parts = []
    thickness = .22
    top = elevation-slab_thickness
    beam_base = round(top-.24, 3)

    def box(kind, corner, z, spans, height):
        return {
            "kind": kind, "level": 0,
            "position": dict(zip(("x", "y", "z"), (round(corner[0], 3), round(corner[1], 3), z))),
            "dimensions": dict(zip(("width", "depth", "height"), (round(spans[0], 3), round(spans[1], 3), height))),
        }

    for rect in projections:
        depth, width = rect[axis+2]-rect[axis], rect[cross+2]-rect[cross]
        if depth < .05 or depth < intent["reach"]-.035:
            continue
        if width < 1.20:
            raise ValueError("The projected bay is too narrow to place both posts.")
        beam = list(rect[:2])
        beam[axis] = rect[axis+2]-thickness if high else rect[axis]
        spans = [thickness, thickness]
        spans[cross] = width
        parts.append(box("beam", beam, beam_base, spans, .24))
        for along in (rect[cross]+.09, rect[cross+2]-.09-thickness):
            corner = beam.copy()
            corner[cross] = along
            center = [value+thickness/2 for value in corner]
            a, b = (entrance_path.get(key) for key in ("start", "end"))
            if a and b:
                vx, vy = b["x"]-a["x"], b["y"]-a["y"]
                span_sq = vx*vx+vy*vy
                if span_sq:
                    t = max(0, min(1, ((center[0]-a["x"])*vx+(center[1]-a["y"])*vy)/span_sq))
                    dx, dy = center[0]-a["x"]-t*vx, center[1]-a["y"]-t*vy
                    if dx*dx+dy*dy < (entrance_path.get("width", 1.2)/2+.20)**2:
                        raise ValueError("A projection post would block the entrance path.")
            parts.append(box("column", corner, 0, (thickness, thickness), beam_base))
    return parts
