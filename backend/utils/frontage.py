"""Resolve road-relative preferences once, in metres, for CAD and Blender."""
import re

SIDES = ("front", "right", "back", "left")
COMPASS = ("south", "east", "north", "west")
MATERIALS = ("concrete", "wall_brick", "wall_painted", "wall_wood")


def normalize_frontage(config):
    if not isinstance(config, dict):
        raise ValueError("Select a frontage configuration.")
    sides = config.get("sides", [])
    gate = config.get("gate", "none")
    try:
        height = float(config.get("height", 1.8))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Enter a wall height in metres.") from None
    material = config.get("material", "concrete")
    connection = config.get("connection", "plot")
    if not isinstance(sides, list) or any(s not in SIDES for s in sides):
        raise ValueError("Choose front, left, right or back boundary walls.")
    if gate not in ("none", "site", "integrated") or connection not in ("plot", "house"):
        raise ValueError("Unsupported gate or wall connection.")
    if material not in MATERIALS or not .5 <= height <= 3:
        raise ValueError("Choose a supported material and a wall height between 0.5 and 3 m.")
    return dict(sides=[s for s in SIDES if s in sides], gate=gate, height=round(height, 2),
                material=material, connection=connection)


def existing_frontage(exterior):
    if "frontage" in exterior:
        return normalize_frontage(exterior["frontage"])
    wall, gate = exterior.get("boundary_wall", {}), exterior.get("gate", {})
    return normalize_frontage(dict(sides=list(SIDES) if wall.get("enabled") else [],
                                    height=wall.get("height", 1.8), material=wall.get("material", "concrete"),
                                    gate="site" if gate and gate.get("enabled", True) else "none"))


def wizard_frontage(text):
    match = re.search(
        r"frontage: (no|(?:front|back|left|right)(?: \+ (?:front|back|left|right))*) boundary walls, "
        r"(no gate|gate at road|gate in house)(?:, (\d+(?:\.\d+)?) m (brick|concrete|painted|wood), "
        r"(return to house|along plot))?\.", text.lower(),
    )
    if match:
        walls, gate, height, finish, join = match.groups()
        return normalize_frontage(dict(
            sides=[] if walls == "no" else walls.split(" + "),
            gate={"no gate":"none", "gate at road":"site", "gate in house":"integrated"}[gate],
            material="concrete" if finish in (None, "concrete") else "wall_"+finish,
            height=height or 1.8, connection="house" if join == "return to house" else "plot",
        ))


def parse_frontage(prompt, base=None):
    """Return None for unrelated instructions so edits preserve existing choices."""
    text = str(prompt or "").split("[DESIGN SPECIFICATION]", 1)[0].split("Current design JSON:", 1)[0]
    text = re.sub(r"[-_]", " ", text.lower()).replace("boundry", "boundary")
    if wizard := wizard_frontage(text):
        special = text.partition("special requirements:")[2]
        return parse_frontage(special, wizard) or wizard
    config = normalize_frontage(base or {})
    wall = r"(?:boundary|compound|perimeter)\s+walls?"
    gate = r"(?:(?:main|entrance|entry|front|vehicle|pedestrian)\s+)*gate"
    negative = (r"\b(?:no|without|remove|delete|omit|exclude|skip|"
                r"(?:do not|don['\u2019]?t|never) (?:use|add|include|build|create|want))\s+"
                r"(?:(?:a|the|any|separate|full|external|brick|concrete|wood|painted)\s+)*")
    if not re.search(r"\b(?:gate|gated entrance|open front(?:age)?|full enclosure|"+wall+r"|side walls?|(?:left|right|front|back|rear) walls? only)\b", text):
        return None
    sides = set(config["sides"])
    if re.search(r"\b(?:open front(?:age)?|gate only|only (?:a )?(?:main )?gate)\b", text):
        sides.clear()
        config["gate"] = "none"
    text = re.sub(r"\b(?:no|without) front (?:boundary )?walls?\s*[,;]?\s*(?:but |and )?(?=(?:left|right|side)\b)", "", text)
    selected = re.search(r"\b((?:left|right|front|back|rear|side)(?:\s*(?:and|,|&|\+)\s*(?:left|right|front|back|rear|side))*)\s+(?:(?:boundary|compound|perimeter) )?walls?\b", text)
    if selected:
        names = re.findall(r"left|right|front|back|rear|side", selected[1].replace("rear", "back"))
        chosen = {"left", "right"} if "side" in names else set()
        chosen.update(set(names) - {"side"})
        if re.search(negative+r"$", text[:selected.start()]):
            sides -= chosen
        elif base and re.search(r"\badd\b", text):
            sides |= chosen
        else:
            sides = chosen
    elif re.search(wall+r"|\bfull enclosure\b", text):
        sides = set(SIDES)
    if re.search(negative+wall, text) or re.search(r"\b(?:no|without) walls?\b|\bno gate (?:or|and) boundary wall", text):
        sides.clear()
    if re.search(r"\b(?:gate|gated entrance)\b", text):
        integrated = re.search(r"integrated (?:main |entrance )?gate|gate (?:integrated|in|at|on|into|attached to) (?:the )?(?:house|garage|porch|facade|building)|gate integrated|(?:directly|direct) (?:main )?(?:entrance )?gate", text)
        if not re.search(r"\b(?:keep|retain) (?:the )?(?:main )?gate", text) or config["gate"] == "none":
            config["gate"] = "integrated" if integrated else "site"
    if re.search(negative+gate+r"\b|(?:no|without) (?:boundary )?walls? (?:or|and) "+gate, text):
        config["gate"] = "none"
    if re.search(r"\bno front (?:boundary )?wall", text):
        sides.discard("front")
    if re.search(r"(?:connect|attach|join|return).{0,30}(?:house|facade|building|porch)", text):
        config["connection"] = "house"
        if not sides and "walls" in text and not re.search(negative+wall, text):
            sides.update(("left","right"))
    if sides:
        height = re.search(r"(\d+(?:\.\d+)?)\s*(ft|feet|m|meters?|metres?)\s*(?:high |tall )?(?:boundary|compound|perimeter|side) walls?\b", text)
        if height:
            config["height"] = float(height[1]) * (.3048 if height[2] in ("ft", "feet") else 1)
        finish = re.search(r"\b(brick|concrete|wood|painted) (?:boundary|compound|perimeter|side) walls?\b", text)
        if finish:
            config["material"] = "concrete" if finish[1] == "concrete" else "wall_" + finish[1]
    return normalize_frontage({**config, "sides": list(sides)})


def requested_frontage(prompt, constraints):
    features = constraints.get("features") or {}
    config = (constraints.get("feature_configs") or {}).get("frontage")
    if config is None and constraints.get("source") not in ("home_wizard", "structured_prompt"):
        previous = constraints.get("reference_design")
        if isinstance(previous, dict) and previous.get("exterior", {}).get("frontage"):
            config = existing_frontage(previous["exterior"])
    if config is None:
        config = {"sides": list(SIDES) if features.get("boundary_wall") else [],
                  "gate": "site" if features.get("entrance_gate") else "none"}
    text = constraints.get("special_requirements") if constraints.get("source") in ("home_wizard", "structured_prompt") else prompt
    return parse_frontage(text, config) or normalize_frontage(config)


def resolve_frontage(doc):
    ext = doc["exterior"]
    config = normalize_frontage(ext["frontage"])
    ext["frontage"] = config
    ground = min(doc["floors"], key=lambda floor: floor["level"])
    site = doc["site"]
    width, depth = (float(site["plot"][k]) for k in ("width", "depth"))
    road = site["road"]["side"]
    mapping = {s: COMPASS[(COMPASS.index(road)+i) % 4] for i, s in enumerate(SIDES)}
    vertical = road in ("east", "west")
    along, across = ("y", "x") if vertical else ("x", "y")
    span = depth if vertical else width
    edge = {"south": 0., "west": 0., "north": depth, "east": width}
    main = next((d for d in ground["doors"] if d.get("type") == "main_entrance"), None)
    garage = next((d for d in ground["doors"] if d.get("type") == "garage_door" and d.get("wall_side") == road), None)
    integrated = config["gate"] == "integrated"
    if not main:
        raise ValueError("Place a main entrance before configuring the frontage.")
    host = garage or main
    if integrated and host.get("wall_side") != road:
        raise ValueError("An integrated gate needs a street-facing garage or main entrance.")
    drive = ext.setdefault("driveway", {})
    vehicle = drive.get("enabled", bool(garage))
    drive["enabled"] = vehicle
    if integrated and host.get("locked") and not host.get("integrated_gate"):
        raise ValueError("Unlock the entrance before integrating the gate.")
    if any(d.get("locked") and d.get("integrated_gate") and (not integrated or d is not host) for d in ground["doors"]):
        raise ValueError("Unlock the entrance before removing the integrated gate.")
    center = float(host["position"][along])
    post = .2
    gate_width = min(span - 2*post, max(3.2, float(host["width"])) if vehicle else 1.2)
    center = max(post+gate_width/2, min(span-post-gate_width/2, center))
    start = round(center-gate_width/2, 3)
    if garage and config["gate"] == "site" and abs(center-host["position"][along]) > (gate_width-host["width"])/2+.001:
        raise ValueError("The driveway gate cannot clear the full garage opening. Move the garage away from the corner.")
    if integrated:
        gate_width = float(host["width"])
        start = round(host["position"][along]-gate_width/2, 3)
    gate = ext.setdefault("gate", {})
    gate.update(enabled=config["gate"] != "none", side=road, axis=along,
                width=gate_width, height=host["height"] if integrated else 2.,
                rotation=90 if vertical else 0,
                position={along: start, across: host["position"][across] if integrated else edge[road], "z": 0.},
                host_door_id=host["id"] if integrated else None)
    for door in ground["doors"] + doc.get("doors", []):
        door.pop("integrated_gate", None)
    if integrated:
        for door in ground["doors"] + doc.get("doors", []):
            if door.get("id") == host["id"]:
                door["integrated_gate"] = True
    site_gate = config["gate"] == "site"
    opening = (start-post, start+gate_width+post) if site_gate else (center-gate_width/2, center+gate_width/2)
    path = ext.setdefault("entrance_path", {})
    entry = main["position"]
    path.update(start={along: round(center if site_gate else entry[along], 3), across: edge[road]},
                end={"x": entry["x"], "y": entry["y"]}, width=1.2)
    length = abs(edge[road]-host["position"][across])
    drive_span = min(span, max(3.2, gate_width))
    drive.update(position={along: min(span-drive_span, max(0., center-drive_span/2)),
                           across: min(edge[road], host["position"][across]), "z": 0.},
                 width=length if vertical else drive_span, depth=drive_span if vertical else length)
    wall = ext.setdefault("boundary_wall", {})
    t = .15
    segments, posts = [], []
    wall.update(enabled=bool(config["sides"]), height=config["height"], thickness=t,
                material=config["material"], segments=segments)
    gate["posts"] = posts
    half = float(doc.get("building", {}).get("wall_thickness", .2))/2
    rooms = []
    for r in ground["rooms"]:
        if r.get("open_air"):
            continue
        p, d = r["position"], r["dimensions"]
        rooms.append((p["x"]-half, p["y"]-half, p["x"]+d["width"]+half, p["y"]+d["depth"]+half))

    # A long diagonal from a vehicle gate can cut through the gatepost or
    # a projecting room. Turn inside the front yard, clear of the building.
    path.pop("via", None)
    if site_gate and abs(center-entry[along]) > gate_width/2 and rooms:
        normal = 0 if vertical else 1
        sign = 1 if edge[road] == 0 else -1
        clearance = min(sign*(r[normal if sign == 1 else normal+2]-edge[road]) for r in rooms)
        if clearance >= 1.1:
            path["width"] = min(1.2, round(clearance-.3, 3))
            turn = round(edge[road]+sign*(clearance+.2)/2, 3)
            path["via"] = [{along: center, across: turn}, {along: entry[along], across: turn}]

    def box(x, y, w, d, target, kind):
        if min(w, d) < .005:
            return
        if any(x < c-.001 and x+w > a+.001 and y < e-.001 and y+d > b+.001 for a,b,c,e in rooms):
            if kind == "post":
                raise ValueError("The gate posts overlap the house. Use an integrated gate or increase the setback.")
            return
        target.append(dict(x=round(x, 4), y=round(y, 4), width=round(w, 4), depth=round(d, 4), side=kind))

    if site_gate:
        for u in (start-post, start+gate_width):
            v = max(0., edge[road]-post)
            box(v if vertical else u, u if vertical else v, post, post, posts, "post")

    def run(side, lo, hi, fixed, cuts):
        upright = side in ("east", "west")
        for a,b,c,d in rooms:
            if upright and fixed < c and fixed+t > a:
                cuts.append((b,d))
            elif not upright and fixed < d and fixed+t > b:
                cuts.append((a,c))
        for left, right in sorted(cuts + [(hi, hi)]):
            stop = min(hi, left)
            if stop > lo:
                if upright:
                    box(fixed, lo, t, stop-lo, segments, side)
                else:
                    box(lo, fixed, stop-lo, t, segments, side)
            lo = max(lo, right)

    sides = {mapping[s] for s in config["sides"]}
    for relative in config["sides"]:
        side = mapping[relative]
        upright = side in ("east", "west")
        fixed = max(0., edge[side]-t)
        lo, hi = 0., depth if upright else width
        cuts = []
        if side == road:
            cuts.append(opening)
            if not site_gate:
                cuts.append((entry[along]-.65, entry[along]+.65))
        elif relative in ("left", "right") and config["connection"] == "house" and rooms:
            # Short returns join the street corners to the first occupied facade.
            near = edge[road] == 0
            axis = 0 if vertical else 1
            face = min(r[axis] for r in rooms) if near else max(r[axis+2] for r in rooms)
            outer = side in ("north", "east")
            candidates = [r for r in rooms if r[axis] <= face+.001 and r[axis+2] >= face-.001]
            corner = max(r[3-axis] for r in candidates) if outer else min(r[1-axis] for r in candidates)
            if near:
                hi = face
            else:
                lo = face
            run(road, corner if outer else t, span-t if outer else corner,
                min(max(face if near else face-t, 0.), (width if vertical else depth)-t), [])
        if relative in ("left", "right"):
            if road in sides:
                if edge[road] == 0:
                    lo += t
                else:
                    hi -= t
            if mapping["back"] in sides and config["connection"] == "plot":
                if edge[road] == 0:
                    hi -= t
                else:
                    lo += t
            if site_gate and (opening[0] < t if edge[side] == 0 else opening[1] > span-t):
                cuts.append((0, post) if edge[road] == 0 else (edge[road]-post, edge[road]))
        run(side, lo, hi, fixed, cuts)
    if site_gate and len(posts) != 2:
        raise ValueError("The entrance needs room for two gate posts.")
    if "features" in doc:
        doc["features"].update(boundary_wall=wall["enabled"], entrance_gate=gate["enabled"])
        doc.setdefault("feature_configs", {})["frontage"] = config
