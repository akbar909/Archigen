"""Pack requested room modules around circulation and optional open space."""

from utils.architectural_schema_v3 import MIN_ROOM_DIMENSIONS


def _zones(strategy, width, depth, variant, *, hall=1.45):
    """Return circulation rectangles and bands served along one long edge."""
    if strategy == "courtyard":
        court_w, court_d = round(width*.19, 2), round(depth*.19, 2)
        left, bottom = round((width-court_w)/2, 2), round((depth-court_d)/2, 2)
        right, top = left+court_w, bottom+court_d
        x0, y0, x1, y1 = left-hall, bottom-hall, right+hall, top+hall
        halls = [(x0, y0, x1, bottom), (x0, top, x1, y1),
                 (x0, bottom, left, top), (right, bottom, x1, top)]
        bands = [(x0, 0, x1, y0, False), (x0, y1, x1, depth, False),
                 (0, y0, x0, y1, True), (x1, y0, width, y1, True)]
        return halls, bands
    if strategy == "linear":
        span = min(depth-hall, max(6.8, depth*.72))
        if variant == 0:
            return [(0, 0, width, hall)], [(0, hall, width, hall+span, False)]
        split = round(span*.53, 2)
        return [(0, split, width, split+hall)], [
            (0, 0, width, split, False), (0, split+hall, width, hall+span, False),
        ]

    ratio = (.41, .53) if strategy in {"mixed", "open_plan"} else (.50, .55)
    split = round((depth-hall) * ratio[variant], 2)
    upper = split + hall
    halls = [(0, split, width, upper)]
    bands = [(0, 0, width, split, False)]
    if strategy == "l_shaped":
        bands.append((0, upper, round(width*(.63 if variant == 0 else .72), 2), depth, False))
    elif strategy == "u_shaped":
        wing = round(width*(.38 if variant == 0 else .40), 2)
        bands.extend([(0, upper, wing, depth, False), (width-wing, upper, width, depth, False)])
    else:
        bands.append((0, upper, width, depth, False))
    return halls, bands


def _minimum(spec, along_y):
    raw = spec["raw"]
    minimum = raw.get("planning_minimum")
    w, d = minimum if isinstance(minimum, tuple) else MIN_ROOM_DIMENSIONS.get(spec["type"], (1.5, 1.8))
    if spec["type"] == "stair_lobby":
        w, d = raw.get("stair_lobby_minimum", (3.15, 4.95))
    dims = raw.get("dimensions", {})
    if raw.get("locked") and isinstance(dims, dict):
        w, d = float(dims.get("width", w)), float(dims.get("depth", d))
    return (d, w) if along_y else (w, d)


def _pack_bands(modules, bands, orientation, variant):
    lengths = [round((b[3]-b[1]) if b[4] else (b[2]-b[0]), 2) for b in bands]
    depths = [round((b[2]-b[0]) if b[4] else (b[3]-b[1]), 2) for b in bands]
    max_x, max_y = max(b[2] for b in bands), max(b[3] for b in bands)
    public = {"living_room", "drawing_room", "dining_room", "kitchen", "foyer", "garage"}
    frontier = [(0.0, tuple(() for _ in bands), tuple(0.0 for _ in bands))]
    for index, module in enumerate(modules):
        spec = module[0]
        next_frontier = []
        for cost, assignment, used in frontier:
            for j, band in enumerate(bands):
                minimums = [_minimum(member, band[4]) for member in module]
                required = sum(pair[0] for pair in minimums)
                if used[j]+required > lengths[j]+.001 or any(pair[1] > depths[j]+.001 for pair in minimums):
                    continue
                if any(member["raw"].get("locked") and abs(pair[1]-depths[j]) > .001 for member, pair in zip(module, minimums)):
                    continue
                if spec["type"] == "stair_lobby" and j != 0:
                    continue
                x, y = (band[0]+band[2])/2/max_x, (band[1]+band[3])/2/max_y
                from_road = {"south": y, "north": 1-y, "west": x, "east": 1-x}[orientation]
                preference = spec["raw"].get("preferred_location")
                if preference == "front" or (not preference and spec["type"] in public):
                    penalty = from_road
                elif preference == "back" or spec["type"] in {"bedroom", "master_bedroom"}:
                    penalty = 1-from_road
                elif preference == "center":
                    penalty = abs(from_road-.5)
                else:
                    penalty = .2
                previous_types = {modules[k][0]["type"] for k in assignment[j]}
                if spec["type"] in public and previous_types & public:
                    penalty -= .12
                new = assignment[:j] + (assignment[j]+(index,),) + assignment[j+1:]
                occupied = used[:j] + (round(used[j]+required, 2),) + used[j+1:]
                next_frontier.append((cost+penalty, new, occupied))
        remaining = len(modules)-index-1
        next_frontier = [state for state in next_frontier if sum(not row for row in state[1]) <= remaining]
        frontier = sorted(next_frontier, key=lambda state: (
            round(state[0], 5), tuple(-len(row) if variant == 0 else len(row) for row in state[1]), state[1],
        ))[:40]
        if not frontier:
            raise ValueError("The room program does not fit the selected circulation and footprint.")
    return frontier[0][1]


def pack_concept(engine, specs, strategy, width, depth, left, front, level, variant, orientation):
    """Place rectangular rooms without moving their common circulation edges."""
    rotate_linear = strategy == "linear" and depth > width*1.12
    hall = 1.5 if any(isinstance(spec["raw"].get("planning_minimum"), tuple) for spec in specs) else 1.45
    zone_width, zone_depth = (depth, width) if rotate_linear else (width, depth)
    halls, bands = _zones(strategy, zone_width, zone_depth, variant, hall=hall)
    if rotate_linear:
        halls = [(y0,x0,y1,x1) for x0,y0,x1,y1 in halls]
        bands = [(y0,x0,y1,x1,True) for x0,y0,x1,y1,_ in bands]
    if any(x1-x0 < 1 or y1-y0 < 1 for x0, y0, x1, y1, *_ in halls+bands):
        raise ValueError("The buildable envelope is too small for these circulation zones.")
    if level and strategy != "courtyard" and len(bands) > 1:
        # Recess the outer face; the central access edge stays aligned.
        # A shallow backed projection on the other schemes uses reserved plot space.
        for j in range(1, len(bands)):
            x0, y0, x1, y1, axis = bands[j]
            bands[j] = (x0, y0, x1, round(y1-(.50 if variant == 0 else .8), 2), axis)
    sources = {spec["raw"].get("id"): spec for spec in specs if spec["raw"].get("id")}
    modules, consumed = [], set()
    for spec in sorted(specs, key=lambda r: (
        r["type"] != "stair_lobby", not r["raw"].get("ensuite_id"),
        r["type"] in {"balcony", "terrace"},
    )):
        if id(spec) in consumed or spec["raw"].get("ensuite_for_room_id") in sources:
            continue
        suite = sources.get(spec["raw"].get("ensuite_id"))
        modules.append((spec, suite) if suite else (spec,))
        if suite:
            consumed.add(id(suite))
    assignment = _pack_bands(modules, bands, orientation, variant)
    rooms = []

    def add(spec, x0, y0, x1, y1, default_id):
        kind = spec["type"]
        room = engine._create_room_dict(
            room_id=spec["raw"].get("id") or default_id, name=spec["name"], room_type=kind,
            x=round(x0+left, 2), y=round(y0+front, 2), z=3.0*level,
            w=round(x1-x0, 2), d=round(y1-y0, 2),
            materials=engine._default_materials(kind), floor_idx=level,
        )
        if kind in {"balcony", "terrace"}:
            room["open_air"] = True
        rooms.append(room)

    for index, (x0, y0, x1, y1) in enumerate(halls):
        add({"type": "hallway", "name": "Circulation Hall", "raw": {}},
            x0, y0, x1, y1, f"concept_hall_{level}_{index}")
    if strategy == "courtyard" and level == 0:
        west, east = halls[2], halls[3]
        add({"type": "garden", "name": "Courtyard", "raw": {}},
            west[2], west[1], east[0], east[3], "courtyard_ground")
        rooms[-1]["open_air"] = True
    for index, (band, row) in enumerate(zip(bands, assignment)):
        x0, y0, x1, y1, along_y = band
        start, end = (y0, y1) if along_y else (x0, x1)
        members = [member for module_id in row for member in modules[module_id]]
        minima = [_minimum(member, along_y)[0] for member in members]
        weights = [
            0 if member["type"] == "stair_lobby" or member["raw"].get("locked")
            else 2 if member["raw"].get("preferred_size") == "large" or member["type"] == "living_room"
            else .55 if "bath" in member["type"] or member["raw"].get("preferred_size") == "small"
            else 1
            for member in members
        ]
        remaining = max(0, end-start-sum(minima))
        cursor = start
        for j, (member, minimum, weight) in enumerate(zip(members, minima, weights)):
            finish = min(end, round(cursor+minimum+(remaining*weight/sum(weights) if weight else 0), 2))
            if j == len(members)-1 and weight:
                finish = end
            if along_y:
                add(member, x0, cursor, x1, finish, f"concept_{level}_{index}_{j}")
            else:
                add(member, cursor, y0, finish, y1, f"concept_{level}_{index}_{j}")
            cursor = finish
    engine._copy_requested_room_metadata(rooms, specs)
    return rooms
