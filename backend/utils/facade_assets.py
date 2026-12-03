"""Stage reviewed catalog models on the road-facing ground-floor walls."""

from utils.asset_catalog import _entry


PANEL_PATH = "architecture/walls/designs"
SCONCE_PATH = "lighting/wall_sconces"
# Canonical outward direction, viewer wall side, and viewer yaw.
FRONTAGES = {
    "south": ("x", "y", -1, "back", 0),
    "north": ("x", "y", 1, "front", 180),
    "west": ("y", "x", -1, "left", 270),
    "east": ("y", "x", 1, "right", 90),
}
TRADITIONAL_STYLES = {"mediterranean", "traditional", "classic", "colonial", "victorian", "rustic"}
LIGHT_PANEL_STYLES = TRADITIONAL_STYLES | {"brutalist", "scandinavian", "tropical"}
WALL_GAP = .14
MOUNT_GAP = .012


def _free_centers(start, end, width, occupied):
    """Return center intervals with clearance on both sides of the model."""
    padding = width / 2 + WALL_GAP
    lower, upper = start + padding, end - padding
    spans = []
    for left, right in sorted(occupied):
        cut_start, cut_end = left - padding, right + padding
        if cut_end <= lower:
            continue
        if cut_start >= upper:
            break
        if lower < cut_start:
            spans.append((lower, cut_start))
        lower = cut_end
    if lower < upper:
        spans.append((lower, upper))
    return spans


def _catalog_asset(folder, name, height):
    entry = _entry(f"assets/{folder}/{name}.glb", "facade")
    factor = height / entry["dimensions"]["height"]
    return entry, {key: round(value * factor, 4) for key, value in entry["dimensions"].items()}


def refresh_facade_assets(doc):
    """Refresh automatic placements while retaining editor edits and deletions."""
    site = doc.get("site", {})
    road = site.get("road", {}).get("side")
    ground = next((floor for floor in doc["floors"] if floor["level"] == 0), None)
    if road not in FRONTAGES or ground is None or not site.get("plot"):
        return

    exterior = doc.setdefault("exterior", {})
    deleted = set(map(str, doc.get("deleted_furniture_ids", [])))
    previous = exterior.get("assets", [])
    if not isinstance(previous, list):
        return
    assets = [item for item in previous if isinstance(item, dict) and str(item.get("id")) not in deleted
              and (not item.get("generated_facade") or item.get("client_edited_3d"))]
    reserved = deleted | {str(item.get("id")) for item in assets}
    axis, cross, direction, wall_side, rotation = FRONTAGES[road]
    limit = site["plot"]["width" if cross == "x" else "depth"]
    edge = limit if direction > 0 else 0
    elevation = ground["elevation"]
    walls = [wall for wall in ground["walls"] if wall.get("side") == road
             and wall.get("type") == "exterior" and wall.get("role") != "balcony_guard"]
    openings = ground["doors"] + ground["windows"]
    entrance = next((door for door in ground["doors"] if door.get("type") == "main_entrance"), None)
    architecture = doc.get("architecture", {})
    facade = architecture.get("facade", {})
    relief = facade.get("details", []) + architecture.get("projection_supports", [])
    span_key, depth_key = ("width", "depth") if axis == "x" else ("depth", "width")

    def slots(wall, dimensions, bottom):
        start, end = sorted((wall["start"][axis], wall["end"][axis]))
        face = wall["start"][cross] + direction * wall.get("thickness", .20) / 2
        reach = face + direction * (dimensions["depth"] + MOUNT_GAP)
        if direction * (edge - reach) < .03:
            return []
        height = dimensions["height"]
        if bottom + height + .12 > min(wall.get("height", ground["floor_height"]), ground["floor_height"]):
            return []
        z = elevation + bottom

        def overlaps_height(base, size):
            return base < z + height + WALL_GAP and base + size > z - WALL_GAP

        occupied = [(o["position"][axis] - o["width"] / 2, o["position"][axis] + o["width"] / 2)
                    for o in openings if o.get("wall_id") == wall["id"]
                    and overlaps_height(o["position"]["z"], o["height"])]
        near, far = sorted((face, reach))
        for detail in relief:
            position, size = detail["position"], detail["dimensions"]
            if (position[cross] < far + WALL_GAP and position[cross] + size[depth_key] > near - WALL_GAP
                    and overlaps_height(position["z"], size["height"])):
                occupied.append((position[axis], position[axis] + size[span_key]))
        for item in assets + ground["furniture"]:
            if item.get("wall_id") != wall["id"] or item.get("wall_face") != "exterior":
                continue
            size, position = item["dimensions"], item["position"]
            if overlaps_height(position["z"] + item.get("mount_height", 0), size["height"]):
                half = size["width"] / 2
                occupied.append((position[axis] - half, position[axis] + half))
        return _free_centers(start, end, dimensions["width"], occupied)

    def place(instance_id, asset, dimensions, wall, center, bottom, span):
        face = wall["start"][cross] + direction * wall.get("thickness", .20) / 2
        half = dimensions["width"] / 2
        boundary = {"minX": face, "maxX": face, "minY": face, "maxY": face, "base": elevation,
                    "height": min(wall.get("height", ground["floor_height"]), ground["floor_height"])}
        boundary[f"min{axis.upper()}"] = round(span[0] - half, 4)
        boundary[f"max{axis.upper()}"] = round(span[1] + half, 4)
        assets.append({
            "id": instance_id, "name": asset["name"], "generated_facade": True,
            "category": asset["category"], "asset_group": asset["group"],
            "asset_id": asset["id"], "model_id": asset["id"], "s3_key": asset["s3_key"],
            "canonical_yaw_offset_deg": asset["canonical_yaw_offset_deg"],
            "canonical_pitch_offset_deg": asset["canonical_pitch_offset_deg"],
            "mounting": asset["mounting"], "wall_orientation_version": asset["mounting"]["orientation_version"],
            "room_id": "exterior_ground", "wall_id": wall["id"], "wall_mounted": True,
            "wall_face": "exterior", "wall_side": wall_side, "anchor_wall": road,
            "boundary_bounds": boundary,
            "wall_anchor": {axis: round(center, 4), cross: round(face, 4)},
            "wall_normal": {"x": direction if cross == "x" else 0, "y": 0,
                            "z": -direction if cross == "y" else 0},
            "position": {axis: round(center, 4), cross: round(face + direction * (dimensions["depth"] / 2 + MOUNT_GAP), 4),
                         "z": elevation},
            "dimensions": dimensions, "mount_height": bottom, "rotation": rotation, "rotation_y": rotation,
        })

    style = doc.get("project", {}).get("style")
    if entrance and exterior.get("exterior_lighting") is not False:
        host = next((wall for wall in walls if wall["id"] == entrance.get("wall_id")), None)
        if host:
            sconce = "stylized_gothic_wall_torch_01" if style in TRADITIONAL_STYLES else "wall_lamp_02"
            scale = .54 if style in TRADITIONAL_STYLES else .34
            asset, dimensions = _catalog_asset(SCONCE_PATH, sconce, scale)
            bottom = 1.68 - scale / 2
            door_center = entrance["position"][axis]
            offset = entrance["width"] / 2 + dimensions["width"] / 2 + .25
            for suffix, sign in (("left", -1), ("right", 1)):
                instance_id = f"facade_sconce_{suffix}"
                desired = door_center + sign * offset
                if instance_id in reserved:
                    continue
                span = next((span for span in slots(host, dimensions, bottom) if span[0] <= desired <= span[1]), None)
                if span:
                    place(instance_id, asset, dimensions, host, desired, bottom, span)

    if "facade_accent_panel" not in reserved:
        color = facade.get("color", "#FFFFFF")
        dark = sum(int(color[index:index + 2], 16) for index in (1, 3, 5)) < 345
        name = "wall_panel_01" if dark or style in LIGHT_PANEL_STYLES else "wall_panel_02"
        for size in (1.30, .95, .68):
            asset, dimensions = _catalog_asset(PANEL_PATH, name, size)
            bottom = 1.52 - size / 2
            candidates = [(hi - lo, -abs(wall["start"][cross] - edge), wall["id"], (lo + hi) / 2, wall, (lo, hi))
                          for wall in walls for lo, hi in slots(wall, dimensions, bottom)]
            if candidates:
                _, _, _, center, wall, span = max(candidates, key=lambda item: item[:4])
                place("facade_accent_panel", asset, dimensions, wall, center, bottom, span)
                break

    if assets or "assets" in exterior:
        exterior["assets"] = assets
