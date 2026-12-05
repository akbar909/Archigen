"""Architectural intent and deterministic comparisons of resolved geometry."""

import re
from collections import defaultdict


STRATEGIES = ("l_shaped", "u_shaped", "courtyard", "central", "open_plan", "linear", "mixed")
STYLE_PROFILES = {
    "modern_minimalist": ("flat", "central", "#E8E3DA", "wall_painted", .18, .95, 1.15),
    "contemporary": ("shed", "mixed", "#D3CEC4", "wall_wood", .28, 1.25, 1.28),
    "mediterranean": ("hip", "courtyard", "#F0D8BA", "wall_brick", .25, 1.10, .85),
    "scandinavian": ("gable", "linear", "#EAE8E2", "wall_wood", .22, .85, 1.08),
    "brutalist": ("flat", "l_shaped", "#B4B0A6", "concrete", .38, 1.45, .82),
    "tropical": ("hip", "u_shaped", "#DDD3B4", "wall_wood", .48, 1.35, 1.25),
}
_STRATEGY_WORDS = {
    "l_shaped": r"\bl[\s-]shaped\b(?!\s+(?:stairs?\b|staircase\b|sofa\b))",
    "u_shaped": r"\bu[\s-]shaped\b(?!\s+(?:stairs?\b|staircase\b|sofa\b))",
    "courtyard": r"\bcourtyard\b", "central": r"\bcentral(?:ized)?\s+(?:layout|plan|hub)\b",
    "open_plan": r"\bopen[\s-](?:plan|concept)\b", "linear": r"\blinear\s+(?:layout|plan)\b",
    "mixed": r"\bmixed\s+(?:layout|configuration|plan)\b",
}


def infer_concept(prompt):
    return next((key for key, pattern in _STRATEGY_WORDS.items() if re.search(pattern, prompt, re.I)), None)


def normalize_style(style):
    style = re.sub(r"[\s-]+", "_", str(style).lower().strip())
    return {"minimal": "minimalist", "modern_minimal": "modern_minimalist"}.get(style, style)


def infer_style(prompt):
    return next((style for style in STYLE_PROFILES if re.search(
        r"\b" + style.replace("_", r"[\s-]+") + r"\b", prompt, re.I,
    )), None)


def room_rect(room):
    p, d = room["position"], room["dimensions"]
    return tuple(round(v, 3) for v in (p["x"], p["y"], p["x"] + d["width"], p["y"] + d["depth"]))


def rectangle_cover(include, exclude=()):
    """Return disjoint rectangles covering the difference of two rectangle unions."""
    edges = sorted({x for x0, _, x1, _ in [*include, *exclude] for x in (x0, x1)})
    result, active = [], {}
    for left, right in zip(edges, edges[1:]):
        x = (left + right) / 2
        spans = [(lo, hi) for x0, lo, x1, hi in include if x0 < x < x1]
        cutouts = [(lo, hi) for x0, lo, x1, hi in exclude if x0 < x < x1]
        endpoints = sorted({y for interval in spans + cutouts for y in interval})
        runs = []
        for lo, hi in zip(endpoints, endpoints[1:]):
            mid = (lo + hi) / 2
            if any(a < mid < b for a, b in spans) and not any(a < mid < b for a, b in cutouts):
                if runs and runs[-1][1] == lo:
                    runs[-1] = (runs[-1][0], hi)
                else:
                    runs.append((lo, hi))
        current = {}
        for lo, hi in runs:
            index = active.get((lo, hi))
            if index is None:
                index = len(result)
                result.append((left, lo, right, hi))
            else:
                start, _, _, _ = result[index]
                result[index] = (start, lo, right, hi)
            current[(lo, hi)] = index
        active = current
    return result


def enclosed_voids(rectangles):
    """Return unoccupied rectangles isolated from the outside of a floor plan."""
    if not rectangles:
        return []
    xs = sorted({x for left, _, right, _ in rectangles for x in (left, right)})
    ys = sorted({y for _, bottom, _, top in rectangles for y in (bottom, top)})
    bounds = (xs[0], ys[0], xs[-1], ys[-1])
    cells = {}
    for i, (left, right) in enumerate(zip(xs, xs[1:])):
        for j, (bottom, top) in enumerate(zip(ys, ys[1:])):
            x, y = (left + right) / 2, (bottom + top) / 2
            if not any(a < x < c and b < y < d for a, b, c, d in rectangles):
                cells[i, j] = left, bottom, right, top
    pending = [key for key, (a, b, c, d) in cells.items()
               if a == bounds[0] or b == bounds[1] or c == bounds[2] or d == bounds[3]]
    while pending:
        i, j = pending.pop()
        if cells.pop((i, j), None):
            pending.extend(p for p in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)) if p in cells)
    return rectangle_cover(list(cells.values()))


def design_signature(doc):
    """Normalize room geometry, door adjacency and exterior geometry by plot scale."""
    plot = doc["site"]["plot"]
    w, d = plot["width"], plot["depth"]
    rooms, adjacency, massing = defaultdict(list), set(), {}
    for floor in doc["floors"]:
        level = floor["level"]
        room_keys = {}
        for r in sorted(floor["rooms"], key=room_rect):
            x0, y0, x1, y1 = room_rect(r)
            group = rooms[(level, r["type"])]
            room_keys[r["id"]] = (r["type"], len(group))
            group.append((x0/w, y0/d, (x1-x0)/w, (y1-y0)/d))
        for door in floor.get("doors", []):
            pair = sorted(room_keys[rid] for rid in door.get("connected_room_ids", []) if rid in room_keys)
            if len(pair) == 2:
                adjacency.add((level, *pair))
        massing[level] = [(x0/w, y0/d, x1/w, y1/d)
                          for x0, y0, x1, y1 in rectangle_cover(
                              [room_rect(r) for r in floor["rooms"] if not r.get("open_air")])]
    facade = doc.get("architecture", {}).get("facade", {})
    roof = doc.get("roof", {})
    return rooms, adjacency, massing, (roof.get("type"), roof.get("height"), roof.get("overhang")), (
        facade.get("material"), tuple(sorted(
            (detail["kind"], detail["level"], round(detail["position"]["x"]/w, 2), round(detail["position"]["y"]/d, 2))
            for detail in facade.get("details", [])
        )),
    )


def design_similarity(first, second):
    """Return a 0–1 similarity score, with more weight on the floor plan."""
    a, b = design_signature(first), design_signature(second)
    keys = a[0].keys() | b[0].keys()
    room_distance, room_count = 0, 0
    for key in keys:
        left, right = sorted(a[0].get(key, [])), sorted(b[0].get(key, []))
        room_count += max(len(left), len(right))
        room_distance += abs(len(left) - len(right))
        room_distance += sum(min(1, sum(abs(x-y) for x, y in zip(p, q))) for p, q in zip(left, right))
    adjacency = len(a[1] & b[1]) / len(a[1] | b[1]) if a[1] or b[1] else 1

    def area(rectangles):
        return sum((x1-x0)*(y1-y0) for x0, y0, x1, y1 in rectangles)

    union, intersection = 0, 0
    for level in a[2].keys() | b[2].keys():
        left, right = a[2].get(level, []), b[2].get(level, [])
        overlap = area(left) - area(rectangle_cover(left, right))
        intersection += overlap
        union += area(left) + area(right) - overlap
    footprint = intersection / union if union else 1
    return round(.60 * (1-room_distance/max(1, room_count)) + .15*adjacency
                 + .15*footprint + .05*(a[3] == b[3]) + .05*(a[4] == b[4]), 6)
