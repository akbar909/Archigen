"""Wall network, door, and window generation."""

import copy
import math
import uuid
from typing import Any, Dict, List, Optional, Tuple

from utils.architectural_vertical import _door_sectors, _polygons_overlap
from utils.stair_geometry import stair_approach_box
from utils.architectural_schema_v3 import (
    MIN_ROOM_DIMENSIONS,
    VALID_ORIENTATIONS,
    VALID_ROOM_TYPES,
    VALID_STYLES,
    ft_to_m,
    m_to_ft,
)

class OpeningsMixin:
    def _compute_floor_walls(
        self,
        rooms: List[Dict[str, Any]],
        wall_t: float,
        sb_left: float,
        sb_front: float,
        bldg_w: float,
        bldg_d: float,
    ) -> List[Dict[str, Any]]:
        """
        Extracts unique, clean shared architectural walls.
        Merges coincident partition boundaries and marks exterior vs. interior walls.
        """
        raw_segments = []
        open_air_rooms = {room["id"] for room in rooms if room.get("open_air")}
        for r in rooms:
            rid = r["id"]
            rx = r["position"]["x"]
            ry = r["position"]["y"]
            rz = r["position"]["z"]
            rw = r["dimensions"]["width"]
            rd = r["dimensions"]["depth"]

            # 4 boundaries of the room
            raw_segments.append({"side": "south", "room_id": rid, "x1": rx, "y1": ry, "x2": rx + rw, "y2": ry, "z": rz})
            raw_segments.append({"side": "north", "room_id": rid, "x1": rx, "y1": ry + rd, "x2": rx + rw, "y2": ry + rd, "z": rz})
            raw_segments.append({"side": "west", "room_id": rid, "x1": rx, "y1": ry, "x2": rx, "y2": ry + rd, "z": rz})
            raw_segments.append({"side": "east", "room_id": rid, "x1": rx + rw, "y1": ry, "x2": rx + rw, "y2": ry + rd, "z": rz})

        # Split every collinear run at every room endpoint.  This avoids the old
        # behaviour where a partially overlapping room edge consumed the whole
        # neighbouring wall and produced gaps or duplicate partitions.
        line_groups: Dict[Tuple[str, float, float], List[Dict[str, Any]]] = {}
        for segment in raw_segments:
            horizontal = segment["side"] in ("south", "north")
            axis = "h" if horizontal else "v"
            fixed = segment["y1"] if horizontal else segment["x1"]
            key = (axis, round(fixed, 4), round(segment["z"], 4))
            line_groups.setdefault(key, []).append(segment)

        atomic = []
        for (axis, fixed, z), segments in sorted(line_groups.items()):
            points = sorted({
                round(value, 4)
                for segment in segments
                for value in ((segment["x1"], segment["x2"]) if axis == "h" else (segment["y1"], segment["y2"]))
            })
            for start, end in zip(points, points[1:]):
                if end - start <= 0.01:
                    continue
                middle = (start + end) / 2.0
                covering = []
                for segment in segments:
                    a, b = ((segment["x1"], segment["x2"]) if axis == "h" else (segment["y1"], segment["y2"]))
                    if min(a, b) - 0.01 <= middle <= max(a, b) + 0.01:
                        covering.append(segment)
                if not covering:
                    continue
                connected = sorted({segment["room_id"] for segment in covering})
                side = covering[0]["side"]
                is_ext = len(connected) == 1 or (
                    len(connected) == 2
                    and len(set(connected) & open_air_rooms) == 1
                )
                signature = (axis, fixed, z, tuple(connected), is_ext, side)
                if atomic and atomic[-1]["signature"] == signature and abs(atomic[-1]["end"] - start) < 0.01:
                    atomic[-1]["end"] = end
                else:
                    atomic.append({
                        "axis": axis, "fixed": fixed, "z": z, "start": start, "end": end,
                        "connected": connected, "is_ext": is_ext, "side": side, "signature": signature,
                    })

        walls = []
        for index, item in enumerate(atomic, 1):
            horizontal = item["axis"] == "h"
            x1, y1 = (item["start"], item["fixed"]) if horizontal else (item["fixed"], item["start"])
            x2, y2 = (item["end"], item["fixed"]) if horizontal else (item["fixed"], item["end"])
            thickness = wall_t if item["is_ext"] else min(wall_t, 0.15)
            walls.append({
                "id": f"wall_{'ext' if item['is_ext'] else 'part'}_{index:03d}",
                "type": "exterior" if item["is_ext"] else "interior",
                "side": item["side"],
                "start": {"x": round(x1, 2), "y": round(y1, 2), "z": round(item["z"], 2)},
                "end": {"x": round(x2, 2), "y": round(y2, 2), "z": round(item["z"], 2)},
                "position": {"x": round((x1 + x2) / 2.0, 2), "y": round((y1 + y2) / 2.0, 2), "z": round(item["z"], 2)},
                "dimensions": {
                    "width": round(item["end"] - item["start"], 2) if horizontal else thickness,
                    "depth": thickness if horizontal else round(item["end"] - item["start"], 2),
                    "height": 3.0,
                },
                "thickness": thickness,
                "height": 3.0,
                "connected_rooms": item["connected"],
            })
        for wall in walls:
            if set(wall["connected_rooms"]).issubset(open_air_rooms):
                wall["height"] = wall["dimensions"]["height"] = 1.10
                wall["role"] = "balcony_guard"
        return walls

    # ─── Wall-Hosted Openings (Doors & Windows) ───────────────────────────────

    def _generate_doors(
        self,
        rooms: List[Dict[str, Any]],
        walls: List[Dict[str, Any]],
        is_ground: bool,
        connection_preferences: Optional[List[List[str]]] = None,
        stair_zones: Optional[List[Dict[str, Any]]] = None,
        entrance_side: str = "south",
        open_plan: bool = False,
        check_exterior_path: bool = False,
        prefer_stair_entry: bool = False,
    ) -> List[Dict[str, Any]]:
        """Create openings only on real shared wall segments.

        Door relationships are selected by room function (and explicit prompt
        preferences), then the exact canonical wall id is recorded.  This avoids
        the old behaviour that placed a bathroom door against the first room in
        list order or invented a wall id that did not exist in Blender.
        """
        if not rooms:
            return []

        doors: List[Dict[str, Any]] = []
        room_map = {str(room["id"]): room for room in rooms}

        def type_group(room: Dict[str, Any]) -> str:
            value = str(room.get("type", "")).lower()
            if "bath" in value or "wash" in value: return "bathroom"
            if "bed" in value: return "bedroom"
            if "living" in value or "lounge" in value: return "living_room"
            if "kitchen" in value: return "kitchen"
            if "dining" in value: return "dining_room"
            if "corridor" in value or "hallway" in value: return "corridor"
            if "foyer" in value or "entry" in value: return "foyer"
            if "garage" in value: return "garage"
            return value

        def wall_length(wall: Dict[str, Any]) -> float:
            start, end = wall.get("start", {}), wall.get("end", {})
            return math.hypot(float(end.get("x", 0)) - float(start.get("x", 0)),
                              float(end.get("y", 0)) - float(start.get("y", 0)))

        shared: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        exterior: Dict[str, List[Dict[str, Any]]] = {}
        for wall in walls:
            if wall.get("role") == "balcony_guard":
                continue
            connected = [str(value) for value in wall.get("connected_rooms", []) if str(value) in room_map]
            if len(connected) >= 2:
                # A narrow incidental contact is not a usable doorway. Treating
                # it as circulation used to squeeze a door into a 0.58 m wall.
                if wall_length(wall) < 1.05:
                    continue
                for index, first in enumerate(connected):
                    for second in connected[index + 1:]:
                        shared.setdefault(tuple(sorted((first, second))), []).append(wall)
            elif len(connected) == 1:
                exterior.setdefault(connected[0], []).append(wall)

        def side_for(room: Dict[str, Any], wall: Dict[str, Any]) -> str:
            pos, dim = room["position"], room["dimensions"]
            x0, y0 = float(pos["x"]), float(pos["y"])
            x1, y1 = x0 + float(dim["width"]), y0 + float(dim["depth"])
            start, end = wall.get("start", {}), wall.get("end", {})
            wx = (float(start.get("x", 0)) + float(end.get("x", 0))) / 2.0
            wy = (float(start.get("y", 0)) + float(end.get("y", 0))) / 2.0
            return min(((abs(wy - y0), "south"), (abs(wy - y1), "north"),
                        (abs(wx - x0), "west"), (abs(wx - x1), "east")), key=lambda value: value[0])[1]

        def opening_on_wall(wall: Dict[str, Any], room: Dict[str, Any], width: float, near_corner: bool = True) -> Tuple[str, Dict[str, float]]:
            start, end = wall.get("start", {}), wall.get("end", {})
            x1, y1 = float(start.get("x", 0)), float(start.get("y", 0))
            x2, y2 = float(end.get("x", 0)), float(end.get("y", 0))
            side = side_for(room, wall)
            margin = min(0.35, max(0.12, (wall_length(wall) - width) / 4.0))
            if abs(x2 - x1) >= abs(y2 - y1):
                lo, hi = sorted((x1, x2))
                center = min(max(lo + margin + width / 2.0, (lo + hi) / 2.0), hi - margin - width / 2.0)
                position = {"x": round(center, 2), "y": round((y1 + y2) / 2.0, 2), "z": round(float(room["position"].get("z", 0)), 2)}
            else:
                lo, hi = sorted((y1, y2))
                center = min(max(lo + margin + width / 2.0, (lo + hi) / 2.0), hi - margin - width / 2.0)
                position = {"x": round((x1 + x2) / 2.0, 2), "y": round(center, 2), "z": round(float(room["position"].get("z", 0)), 2)}
            # A doorway beside a stair must open into clear floor area. Try
            # actual offsets before furniture placement; moving the stair later
            # would break the aligned upper-floor opening.
            horizontal = abs(x2 - x1) >= abs(y2 - y1)
            lo, hi = sorted((x1, x2) if horizontal else (y1, y2))
            lower, upper = lo + .12 + width / 2, hi - .12 - width / 2
            if near_corner:
                center = min(upper, lower + .10)
                if horizontal and room.get("layout_profile") == "compact_residential" and type_group(room) == "bedroom":
                    center = max(lower, upper - .10)
                elif room.get("layout_profile") == "compact_residential" and type_group(room) == "bedroom":
                    center = lower
            choices = [center, lower, upper]
            choices.extend(lower + i * .1 for i in range(max(0, int((upper - lower) / .1) + 1)))
            for candidate in sorted(choices, key=lambda value: abs(value - center)):
                px, py = (candidate, position["y"]) if horizontal else (position["x"], candidate)
                candidate_position = {**position, "x": round(px, 2), "y": round(py, 2)}
                if clears_stairs(wall, candidate_position, width, room):
                    position = candidate_position
                    break
            return side, position

        def clears_stairs(wall: Dict[str, Any], position: Dict[str, float], width: float,
                          room: Dict[str, Any]) -> bool:
            horizontal = abs(float(wall["end"]["x"])-float(wall["start"]["x"])) >= abs(float(wall["end"]["y"])-float(wall["start"]["y"]))
            x, y = position["x"], position["y"]
            box = (x-width/2, y-1.15, x+width/2, y+1.15) if horizontal else (x-1.15,y-width/2,x+1.15,y+width/2)
            for core in stair_zones or []:
                cp, cd = core["position"], core["dimensions"]
                if not (box[2] <= cp["x"] or box[0] >= cp["x"]+cd["width"] or box[3] <= cp["y"] or box[1] >= cp["y"]+cd["depth"]):
                    return False
                # A clear aperture is insufficient if its leaf swings into the
                # landing. Use the same sector geometry as vertical preflight.
                door = {"position": position, "width": width,
                        "wall_side": side_for(room, wall)}
                for x0, y0, x1, y1 in core.get("approaches") or [stair_approach_box(core)]:
                    approach = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
                    if any(_polygons_overlap(approach, sector) for sector in _door_sectors(door)):
                        return False
            return True

        def door_room(pair: Tuple[str, str]) -> Dict[str, Any]:
            first, second = pair
            room = room_map[first]
            if room.get("layout_profile") == "compact_residential":
                room = next((candidate for candidate in (room_map[first], room_map[second])
                             if type_group(candidate) in {"bedroom", "bathroom"}), room)
            if type_group(room) == "stair_lobby":
                room = room_map[second]
            return room

        # Build the circulation tree from usable doorways. A long shared wall
        # at the back of a compact stair lobby is not a usable connection when
        # the stair landing occupies the whole approach to it.
        def reaches_road(wall, room, side):
            if not check_exterior_path:
                return True
            horizontal = side in {"south", "north"}
            fixed, along = ("y", "x") if horizontal else ("x", "y")
            fixed_span, along_span = ("depth", "width") if horizontal else ("width", "depth")
            edge = wall["start"][fixed]
            center = (wall["start"][along]+wall["end"][along])/2
            for other in rooms:
                if other is room or other.get("open_air"):
                    continue
                p, d = other["position"], other["dimensions"]
                if not p[along]-.22 < center < p[along]+d[along_span]+.22:
                    continue
                if ((side in {"north", "east"} and p[fixed]+d[fixed_span] > edge+.02)
                        or (side in {"south", "west"} and p[fixed] < edge-.02)):
                    return False
            return True

        if stair_zones:
            for pair, pair_walls in list(shared.items()):
                room = door_room(pair)
                width = .85 if any(type_group(room_map[rid]) == "bathroom" for rid in pair) else .90
                usable = [wall for wall in pair_walls if clears_stairs(wall, opening_on_wall(wall, room, width)[1], width, room)]
                if usable:
                    shared[pair] = usable
                else:
                    del shared[pair]

        # The requested frontage determines both the entry room and its wall.
        # Choosing a living room first used to silently put north-facing homes'
        # entrances on the south side when the living room was at the rear.
        entry = next((room for room in rooms if type_group(room) == "foyer"), None)
        entry = entry or next((room for room in rooms if type_group(room) == "living_room"), None)
        entry = entry or next((room for room in rooms if type_group(room) == "kitchen"), None)
        entry = entry or next((room for room in rooms if type_group(room) != "garage"), rooms[0])
        if is_ground:
            entry_priority = {
                "foyer": 0, "living_room": 1, "drawing_room": 2,
                "corridor": 3, "hallway": 3, "stair_lobby": 3,
                "dining_room": 4, "kitchen": 5,
            }
            has_public_entry_room = any(type_group(room) in entry_priority for room in rooms)
            candidates = [
                (entry_priority.get(type_group(room), 10), -wall_length(wall), str(room["id"]), room, wall)
                for room in rooms
                if (type_group(room) in entry_priority or len(rooms) == 1
                    or (not has_public_entry_room and type_group(room) in {"bedroom", "home_office"}))
                for wall in exterior.get(str(room["id"]), [])
                if side_for(room, wall) == entrance_side and wall_length(wall) >= 1.20
                and reaches_road(wall, room, entrance_side)
                and clears_stairs(
                    wall, opening_on_wall(wall, room, min(1.10, wall_length(wall) - 0.40), near_corner=False)[1],
                    min(1.10, wall_length(wall) - 0.40), room,
                )
            ]
            if not candidates:
                raise ValueError(
                    f"The packed ground floor has no usable {entrance_side}-facing entrance into "
                    "a living room, foyer, or circulation space. Move a public room to that "
                    "frontage or revise the room layout."
                )
            def entrance_score(value):
                priority, _, _, room, wall = value
                if not (prefer_stair_entry and stair_zones):
                    return value[:3]
                position = opening_on_wall(wall, room, min(1.10, wall_length(wall) - .40), near_corner=False)[1]
                a = stair_approach_box(stair_zones[0])
                distance = math.hypot(position["x"]-(a[0]+a[2])/2, position["y"]-(a[1]+a[3])/2)
                return distance + priority*.2, *value[:3]

            _, _, _, entry, host = min(candidates, key=entrance_score)
            width = min(1.10, wall_length(host) - 0.40)
            side, position = opening_on_wall(host, entry, width, near_corner=False)
            doors.append({
                "id": "door_main_entrance", "roomId": entry["id"], "room_id": entry["id"],
                "connected_room_ids": [entry["id"], "exterior"], "wall_id": host["id"],
                "wall": {"south": "front", "north": "back", "west": "left", "east": "right"}[side],
                "wall_side": side, "type": "main_entrance", "position": position,
                "width": width, "height": 2.20, "swing": "inward_right",
            })

        # Garage vehicle openings are exterior; pedestrian access is selected
        # below through the same shared-wall graph as every other room.
        for garage in (room for room in rooms if type_group(room) == "garage"):
            candidates = exterior.get(str(garage["id"]), [])
            if candidates:
                street = [wall for wall in candidates if side_for(garage, wall) == entrance_side
                          and wall_length(wall) >= 2.2 and reaches_road(wall, garage, entrance_side)]
                host = max(street or candidates, key=wall_length)
                width = min(2.80, max(1.80, wall_length(host) - 0.40))
                side, position = opening_on_wall(host, garage, width, near_corner=False)
                doors.append({
                    "id": f"door_garage_roll_{garage['id']}", "roomId": garage["id"], "room_id": garage["id"],
                    "connected_room_ids": [garage["id"], "exterior"], "wall_id": host["id"],
                    "wall": {"south": "front", "north": "back", "west": "left", "east": "right"}[side],
                    "wall_side": side, "type": "garage_door", "position": position,
                    "width": width, "height": 2.40, "swing": "overhead",
                })

        adjacency = {rid: [] for rid in room_map}
        for pair, pair_walls in shared.items():
            adjacency[pair[0]].append((pair[1], pair_walls))
            adjacency[pair[1]].append((pair[0], pair_walls))

        selected: List[Tuple[str, str]] = []
        selected_set = set()

        def select_pair(first: str, second: str) -> bool:
            pair = tuple(sorted((first, second)))
            if first == second or pair not in shared or pair in selected_set:
                return False
            selected.append(pair)
            selected_set.add(pair)
            return True

        def private_ensuite_owner(room_id: str) -> Optional[str]:
            room = room_map[room_id]
            if str(room.get("access", "")).lower() != "ensuite_only":
                return None
            owner = str(room.get("ensuite_for_room_id", ""))
            return owner or None

        # Attached bathrooms are hard instance-level relationships, not type
        # preferences. Each must share a wall and open only to its owner room.
        # Failing here is safer than emitting a bathroom bank or pass-through
        # ensuite that happens to make the generic circulation graph connected.
        for ensuite in (room for room in rooms if private_ensuite_owner(str(room["id"]))):
            ensuite_id = str(ensuite["id"])
            owner_id = private_ensuite_owner(ensuite_id)
            if owner_id not in room_map:
                raise ValueError(
                    f"Ensuite '{ensuite_id}' references missing bedroom '{owner_id}'."
                )
            pair = tuple(sorted((ensuite_id, owner_id)))
            if pair not in shared:
                raise ValueError(
                    f"Ensuite '{ensuite_id}' must share a wall with its bedroom '{owner_id}'."
                )
            select_pair(ensuite_id, owner_id)

        # Explicit prompt edits win whenever those spaces share a partition.
        for preference in connection_preferences or []:
            if not isinstance(preference, (list, tuple)) or len(preference) != 2:
                continue
            left = [room for room in rooms if type_group(room) == str(preference[0])]
            right = [room for room in rooms if type_group(room) == str(preference[1])]
            for first in left:
                match = next((second for second in right if tuple(sorted((str(first["id"]), str(second["id"])))) in shared), None)
                if match:
                    if {type_group(first), type_group(match)} == {"bathroom", "bedroom"} and (
                        first.get("access") == "shared" or match.get("access") == "shared"
                    ):
                        continue
                    select_pair(str(first["id"]), str(match["id"]))

        open_pairs = set()
        if open_plan:
            for pair, hosts in shared.items():
                types = {type_group(room_map[rid]) for rid in pair}
                if len(types) == 2 and types <= {"living_room", "dining_room", "kitchen"} and max(map(wall_length, hosts)) >= 2.7:
                    select_pair(*pair)
                    open_pairs.add(pair)

        # Build one intentional circulation tree instead of selecting a door
        # independently for every room. Independent selection produced cycles
        # and placed two or three doors in compact bedrooms/garages, leaving no
        # viable furniture wall. Explicit user connections are retained first.
        parent = {rid: rid for rid in room_map}
        def find(value: str) -> str:
            while parent[value] != value:
                parent[value] = parent[parent[value]]
                value = parent[value]
            return value
        def union(first: str, second: str) -> None:
            a, b = find(first), find(second)
            if a != b: parent[b] = a
        for first, second in selected:
            union(first, second)

        circulation_groups = {"stair_lobby", "hallway", "corridor", "foyer"}
        public_groups = circulation_groups | {"living_room", "drawing_room", "dining_room", "kitchen", "home_office", "prayer_room"}

        def edge_score(pair: Tuple[str, str]) -> Tuple[float, str, str]:
            first, second = pair
            left, right = type_group(room_map[first]), type_group(room_map[second])
            groups = {left, right}
            if groups <= public_groups:
                functional_penalty = -1.0
            elif groups & circulation_groups:
                functional_penalty = 0.0
            elif groups == {"bedroom", "bathroom"}:
                functional_penalty = 1.0
            elif groups == {"bathroom", "kitchen"}:
                # A bathroom should open to its bedroom or circulation space,
                # never through the kitchen when another shared-wall route is
                # available.
                functional_penalty = 9.0
            elif groups <= {"living_room", "drawing_room", "dining_room", "kitchen"}:
                functional_penalty = 1.5
            elif "garage" in groups:
                functional_penalty = 6.0
            elif "balcony" in groups and any(room.get("layout_profile") == "compact_residential" for room in rooms):
                functional_penalty = 8.0
            elif "bedroom" in groups:
                functional_penalty = 4.0
            else:
                functional_penalty = 3.0
            longest_wall = max(wall_length(wall) for wall in shared[pair])
            return functional_penalty - min(longest_wall, 6.0) * 0.01, first, second

        def edge_allowed(pair: Tuple[str, str]) -> bool:
            first, second = pair
            left, right = room_map[first], room_map[second]
            if {type_group(left), type_group(right)} == {"bathroom", "bedroom"} and (
                left.get("access") == "shared" or right.get("access") == "shared"
            ):
                return False
            first_owner = private_ensuite_owner(first)
            second_owner = private_ensuite_owner(second)
            if first_owner and second != first_owner:
                return False
            if second_owner and first != second_owner:
                return False
            # Bathrooms are destination rooms, never circulation between one
            # another. This is a hard architectural rule for generated plans.
            return not (
                type_group(room_map[first]) == type_group(room_map[second])
                and (type_group(room_map[first]) == "bathroom"
                     or (type_group(room_map[first]) == "bedroom"
                         and any(type_group(value) == "corridor" or value.get("layout_profile") == "compact_residential" for value in rooms)))
            )

        # Garages, powder rooms, and stores are destinations. An extra garage
        # door can consume the clearance needed for the parked car.
        terminal_types = {"bathroom", "storage_room", "garage"}
        if any(room.get("ensuite_id") or type_group(room) in {"corridor", "hallway"}
               or room.get("layout_profile") == "compact_residential" for room in rooms):
            # One public door per bedroom, in addition to its private ensuite.
            # Connecting the graph through a bedroom is not public circulation.
            terminal_types.add("bedroom")
        if any(room.get("layout_profile") == "compact_residential" or room.get("open_air") for room in rooms):
            terminal_types.add("balcony")
            terminal_types.update({"terrace", "garden"})
        public_degree = {rid: 0 for rid in room_map}
        for first, second in selected:
            if private_ensuite_owner(first) == second or private_ensuite_owner(second) == first:
                continue
            public_degree[first] += 1
            public_degree[second] += 1

        def terminal_capacity_available(pair: Tuple[str, str]) -> bool:
            return all(
                type_group(room_map[room_id]) not in terminal_types
                or public_degree[room_id] < 1
                for room_id in pair
            )

        for first, second in sorted(
            (pair for pair in shared if edge_allowed(pair)), key=edge_score
        ):
            if find(first) != find(second) and terminal_capacity_available((first, second)):
                select_pair(first, second)
                union(first, second)
                public_degree[first] += 1
                public_degree[second] += 1

        disconnected = {find(room_id) for room_id in room_map}
        if len(disconnected) > 1:
            blocked_passages = (
                "a bathroom, storage room, or garage" if any(type_group(room) == "garage" for room in rooms)
                else "a bathroom or storage room"
            )
            raise ValueError(
                "The packed floor cannot provide direct circulation to every room "
                f"without using {blocked_passages} as a passage."
            )

        for index, (first, second) in enumerate(selected, 1):
            host = max(shared[(first, second)], key=wall_length)
            room = door_room((first, second))
            primary = str(room["id"])
            width = min(0.85 if type_group(room) == "bathroom" or type_group(room_map[second]) == "bathroom" else 0.90,
                        max(0.65, wall_length(host) - 0.40))
            passage = (first, second) in open_pairs
            if passage:
                width = min(3.20, round(wall_length(host)-.55, 2))
            side, position = opening_on_wall(host, room, width, near_corner=not passage)
            doors.append({
                "id": f"door_{first}_{second}", "roomId": primary, "room_id": primary,
                "connected_room_ids": [first, second], "wall_id": host["id"],
                "wall": {"south": "front", "north": "back", "west": "left", "east": "right"}[side],
                "wall_side": side, "type": "open_passage" if passage else "interior_door", "position": position,
                "width": width, "height": 2.40 if passage else 2.10, "swing": "inward_right",
                "stair_clearance_positioned": bool(stair_zones),
            })

        return doors

    def _generate_concept_windows(self, rooms, walls, orientation, scale):
        window_specs = []
        by_id = {room["id"]: room for room in rooms}
        for wall in walls:
            if wall.get("role") == "balcony_guard" or wall["type"] != "exterior":
                continue
            room = next((by_id[room_id] for room_id in wall["connected_rooms"] if not by_id[room_id].get("open_air")), None)
            if room is None:
                continue
            if room["type"] in {"garage", "hallway", "stair_lobby", "corridor", "closet", "storage_room"}:
                continue
            a, b = wall["start"], wall["end"]
            span = math.hypot(b["x"]-a["x"], b["y"]-a["y"])
            if span < 1.45:
                continue
            bath = "bath" in room["type"]
            principal = room["type"] in {"living_room", "dining_room"} and wall["side"] == orientation
            sill = 1.4 if bath else .65 if principal else .9
            width = min(span-.55, (.8 if bath else 2.45 if principal else 1.55)*scale)
            height = .65 if bath else 1.85 if principal else 1.25
            window_specs.append({
                "id": f"win_{wall['id']}", "wall_id": wall["id"], "wall_side": wall["side"],
                "room_id": room["id"], "roomId": room["id"],
                "position": {"x": round((a["x"]+b["x"])/2, 2), "y": round((a["y"]+b["y"])/2, 2), "z": round(a["z"]+sill, 2)},
                "width": round(width, 2), "height": height, "sill_height": sill,
            })
        return window_specs

    def _generate_windows(
        self,
        rooms: List[Dict[str, Any]],
        walls: List[Dict[str, Any]],
        bldg_w: float,
        bldg_d: float,
        sb_left: float,
        sb_front: float
    ) -> List[Dict[str, Any]]:
        """Places exterior windows only along perimeter building walls."""
        windows = []

        for r in rooms:
            rid = r["id"]
            rx = r["position"]["x"]
            ry = r["position"]["y"]
            rz = r["position"]["z"]
            rw = r["dimensions"]["width"]
            rd = r["dimensions"]["depth"]
            rtype = r["type"]
            is_bath = "bath" in rtype
            if r.get("open_air"):
                continue
            if r.get("layout_profile") == "compact_residential" and rtype == "bedroom" and abs(rx - sb_left) < .01:
                # Put glazing at the foot end, leaving a solid backing wall
                # for a full-length bed. Two centred windows consume both
                # usable headboard walls of these compact rooms.
                windows.append({
                    "id": f"win_{rid}_west", "room_id": rid, "roomId": rid,
                    "wall": "left", "wall_side": "west",
                    "position": {"x": rx, "y": round(ry+.60, 2), "z": rz+.9},
                    "width": .80, "height": 1.30, "sill_height": .90,
                })
                continue

            # South exterior window (front facing road)
            if abs(ry - sb_front) < 0.25 and rtype != "garage":
                is_living = "living" in rtype
                win_w = 2.40 if is_living else (1.00 if is_bath else 1.60)
                # Offset if room front wall has the main entrance door
                has_front_door = (rtype == "living_room") or (r == rooms[0])
                win_x = round(rx + rw * 0.25, 2) if has_front_door else round(rx + rw * 0.5, 2)
                windows.append({
                    "id": f"win_{rid}_south",
                    "roomId": rid,
                    "room_id": rid,
                    "wall": "front",
                    "wall_side": "south",
                    "position": {"x": win_x, "y": round(ry, 2), "z": round(rz + (1.2 if is_bath else 0.9), 2)},
                    "width": win_w,
                    "height": 0.90 if is_bath else 1.50,
                    "sill_height": 1.30 if is_bath else 0.80,
                })

            # North exterior window (rear facing)
            if abs((ry + rd) - (sb_front + bldg_d)) < 0.25:
                win_w = 1.00 if is_bath else (1.80 if "bed" in rtype else (1.40 if "office" in rtype else 0.90))
                windows.append({
                    "id": f"win_{rid}_north",
                    "roomId": rid,
                    "room_id": rid,
                    "wall": "back",
                    "wall_side": "north",
                    "position": {"x": round(rx + rw * 0.5, 2), "y": round(ry + rd, 2), "z": round(rz + (1.2 if is_bath else 0.9), 2)},
                    "width": win_w,
                    "height": 0.90 if is_bath else 1.40,
                    "sill_height": 1.30 if is_bath else 0.90,
                })

            # West exterior window (left flank)
            if abs(rx - sb_left) < 0.25 and rtype != "garage":
                win_w = 1.00 if is_bath else 1.50
                windows.append({
                    "id": f"win_{rid}_west",
                    "roomId": rid,
                    "room_id": rid,
                    "wall": "left",
                    "wall_side": "west",
                    "position": {"x": round(rx, 2), "y": round(ry + rd * 0.5, 2), "z": round(rz + (1.2 if is_bath else 0.9), 2)},
                    "width": win_w,
                    "height": 0.90 if is_bath else 1.30,
                    "sill_height": 1.30 if is_bath else 0.90,
                })

            # East exterior window (right flank)
            if abs((rx + rw) - (sb_left + bldg_w)) < 0.25:
                win_w = 1.00 if is_bath else (1.40 if "kitchen" in rtype else 1.60)
                windows.append({
                    "id": f"win_{rid}_east",
                    "roomId": rid,
                    "room_id": rid,
                    "wall": "right",
                    "wall_side": "east",
                    "position": {"x": round(rx + rw, 2), "y": round(ry + rd * 0.5, 2), "z": round(rz + (1.2 if is_bath else 0.9), 2)},
                    "width": win_w,
                    "height": 0.90 if is_bath else 1.30,
                    "sill_height": 1.30 if is_bath else 0.90,
                })

        return windows
