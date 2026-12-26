"""
architectural_schema_v3.py
===========================
Defines the unified Architectural JSON Schema v3.0 for ArchiGen.
Acts as the Single Source of Truth across the 2D floor plan,
Blender procedural 3D generation, and Three.js viewer.
"""

from typing import Any, Dict, List, Tuple
from jsonschema import Draft7Validator, ValidationError
from utils.architectural_concepts import STRATEGIES

# ─── Unit Conversion Helpers ──────────────────────────────────────────────────
METERS_PER_FOOT = 0.3048
FEET_PER_METER = 3.28084

def ft_to_m(val: float) -> float:
    return round(float(val) * METERS_PER_FOOT, 3)

def m_to_ft(val: float) -> float:
    return round(float(val) * FEET_PER_METER, 2)


# ─── Architectural Constants & Standard Budgets ───────────────────────────────
VALID_STYLES = [
    "modern", "contemporary", "minimalist", "scandinavian",
    "industrial", "classic", "coastal", "biophilic", "mediterranean", "cozy",
    "modern_minimalist", "brutalist", "tropical",
]

VALID_ROOM_TYPES = [
    "living_room", "bedroom", "master_bedroom", "guest_room", "kitchen",
    "dining_room", "bathroom", "master_bathroom", "powder_room",
    "home_office", "hallway", "corridor", "foyer", "laundry", "garage",
    "balcony", "terrace", "pantry", "closet", "drawing_room",
    "prayer_room", "storage_room", "servant_room", "garden", "stair_lobby"
]

VALID_ORIENTATIONS = ["north", "south", "east", "west"]

VALID_ROOF_TYPES = ["flat", "parapet", "gable", "hip", "shed"]

# Minimum room dimensions in meters [width, depth]
MIN_ROOM_DIMENSIONS = {
    "living_room": (3.6, 3.6),
    # These spans include a usable door approach and furniture circulation,
    # not just the bare object footprint.
    "bedroom": (3.6, 3.6),
    "master_bedroom": (3.8, 3.8),
    "guest_room": (2.8, 3.0),
    "kitchen": (3.0, 3.0),
    "dining_room": (3.0, 3.2),
    "bathroom": (1.5, 2.0),
    "master_bathroom": (1.8, 2.4),
    "powder_room": (1.2, 1.4),
    "home_office": (2.4, 2.7),
    "hallway": (1.0, 1.5),
    "corridor": (1.0, 2.0),
    "foyer": (1.5, 1.8),
    "laundry": (1.5, 1.8),
    # A standard single-car bay is 5.0 m deep; longer vehicles can request a
    # large garage. Keeping the standard minimum at 5.0 m leaves room for an
    # explicit circulation hall in dense residential programs.
    "garage": (3.2, 4.9),
    "balcony": (1.5, 2.4),
    "pantry": (1.2, 1.5),
    "closet": (1.2, 1.5),
    "drawing_room": (3.2, 3.2),
    "prayer_room": (2.0, 2.4),
    "storage_room": (1.5, 1.8),
    "servant_room": (2.7, 3.0),
    "garden": (2.0, 2.4),
    "terrace": (1.5, 2.4),
    "stair_lobby": (2.7, 4.0),
}

# ─── Architectural JSON Schema v3.0 (Draft-07) ────────────────────────────────
ARCHITECTURAL_SCHEMA_V3: Dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "ArchiGen Architectural JSON Specification v3.0",
    "type": "object",
    "required": ["schema_version", "project", "site", "building", "floors"],
    "properties": {
        "schema_version": {
            "type": "string",
            "enum": ["3.0", "3.0.0"]
        },
        "project": {
            "type": "object",
            "required": ["name", "unit", "style", "orientation"],
            "properties": {
                "name": {"type": "string", "minLength": 1},
                "unit": {"type": "string", "enum": ["meters", "ft", "m"]},
                "style": {"type": "string"},
                "orientation": {"type": "string", "enum": VALID_ORIENTATIONS}
            }
        },
        "site": {
            "type": "object",
            "required": ["plot", "road", "setbacks"],
            "properties": {
                "plot": {
                    "type": "object",
                    "required": ["width", "depth"],
                    "properties": {
                        "width": {"type": "number", "minimum": 5.0},
                        "depth": {"type": "number", "minimum": 5.0}
                    }
                },
                "road": {
                    "type": "object",
                    "required": ["side"],
                    "properties": {
                        "side": {"type": "string", "enum": VALID_ORIENTATIONS},
                        "width": {"type": "number", "minimum": 0}
                    }
                },
                "setbacks": {
                    "type": "object",
                    "required": ["front", "back", "left", "right"],
                    "properties": {
                        "front": {"type": "number", "minimum": 0},
                        "back": {"type": "number", "minimum": 0},
                        "left": {"type": "number", "minimum": 0},
                        "right": {"type": "number", "minimum": 0}
                    }
                }
            }
        },
        "building": {
            "type": "object",
            "required": ["width", "depth", "wall_thickness", "floors"],
            "properties": {
                "width": {"type": "number", "minimum": 3.0},
                "depth": {"type": "number", "minimum": 3.0},
                "wall_thickness": {"type": "number", "minimum": 0.1, "maximum": 0.5},
                "slab_thickness": {"type": "number", "minimum": 0.1, "maximum": 0.4},
                "floors": {"type": "integer", "minimum": 1, "maximum": 4}
            }
        },
        "floors": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "level", "elevation", "floor_height", "rooms"],
                "properties": {
                    "id": {"type": "string"},
                    "level": {"type": "integer", "minimum": 0},
                    "elevation": {"type": "number", "minimum": 0},
                    "floor_height": {"type": "number", "minimum": 2.2, "maximum": 5.0},
                    "rooms": {
                        "type": "array",
                        "minItems": 1,
                        "items": {
                            "type": "object",
                            "required": ["id", "type", "position", "dimensions"],
                            "properties": {
                                "id": {"type": "string"},
                                "name": {"type": "string"},
                                "type": {"type": "string"},
                                "ceiling_height": {"type": "number", "exclusiveMinimum": 0},
                                "position": {
                                    "type": "object",
                                    "required": ["x", "y", "z"],
                                    "properties": {
                                        "x": {"type": "number"},
                                        "y": {"type": "number"},
                                        "z": {"type": "number"}
                                    }
                                },
                                "dimensions": {
                                    "type": "object",
                                    "required": ["width", "depth", "height"],
                                    "properties": {
                                        "width": {"type": "number", "minimum": 1.0},
                                        "depth": {"type": "number", "minimum": 1.0},
                                        "height": {"type": "number", "minimum": 2.0}
                                    }
                                },
                                "materials": {"type": "object"}
                            }
                        }
                    },
                    "walls": {"type": "array", "items": {"$ref": "#/definitions/editor_wall"}},
                    "doors": {"type": "array", "items": {"$ref": "#/definitions/editor_opening"}},
                    "windows": {"type": "array", "items": {"$ref": "#/definitions/editor_opening"}},
                    "stairs": {"type": "array", "items": {"$ref": "#/definitions/editor_stair"}},
                    "stair_openings": {"type": "array", "items": {"$ref": "#/definitions/editor_stair"}},
                    "furniture": {"type": "array", "items": {"$ref": "#/definitions/editor_furniture"}},
                    "ceiling": {"type": "object"}
                }
            }
        },
        "roof": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": VALID_ROOF_TYPES},
                "height": {"type": "number"},
                "overhang": {"type": "number"},
                "material": {"type": "string"},
                "elevation": {"type": "number"}
            }
        },
        "architecture": {
            "type": "object",
            "properties": {
                "layout_strategy": {"enum": [*STRATEGIES, "existing"]},
                "requested_strategy": {"enum": list(STRATEGIES)},
                "upper_projection": {"type": "object", "required": ["mode"], "properties": {
                    "mode": {"enum": ["none", "cantilever", "columns"]},
                    "side": {"enum": VALID_ORIENTATIONS},
                    "reach": {"type": "number", "minimum": .20, "maximum": 2.50},
                    "bay": {"type": "array", "minItems": 4, "maxItems": 4,
                            "items": {"type": "number", "minimum": 0}},
                }, "if": {"properties": {"mode": {"enum": ["cantilever", "columns"]}}},
                    "then": {"required": ["side", "reach"]}},
                "projection_supports": {"type": "array", "items": {"allOf": [
                    {"$ref": "#/definitions/envelope_box"},
                    {"required": ["kind", "level"], "properties": {
                        "kind": {"enum": ["column", "beam"]},
                        "level": {"type": "integer", "minimum": 0},
                    }},
                ]}},
                "circulation": {"enum": ["spine", "ring", "gallery", "existing"]},
                "adjacency_preferences": {"type": "array", "items": {
                    "type": "array", "minItems": 2, "maxItems": 2, "items": {"type": "string"},
                }},
                "adjacency_matched": {"type": "integer", "minimum": 0},
                **{key: {"type": "number", "minimum": 0, "maximum": 1}
                   for key in ("wet_core_alignment", "similarity_to_reference")},
                "floors": {"type": "array", "items": {"type": "object", "properties": {
                    "level": {"type": "integer", "minimum": 0},
                    "zones": {"type": "object", "additionalProperties": {
                        "type": "array", "items": {"type": "string"},
                    }},
                    **{field: {"type": "array", "items": {"$ref": "#/definitions/envelope_box"}}
                       for field in ("volumes", "setbacks", "projections")},
                }}},
                "roof_sections": {"type": "array", "items": {"allOf": [
                    {"$ref": "#/definitions/envelope_box"},
                    {"required": ["level", "type", "material", "overhang"], "properties": {
                        "level": {"type": "integer", "minimum": 0},
                        "type": {"enum": VALID_ROOF_TYPES},
                        "material": {"type": "string"},
                        "overhang": {"type": "number", "minimum": 0, "maximum": 1},
                        "pitch_bounds": {"type": "array", "minItems": 4, "maxItems": 4,
                                         "items": {"type": "number"}},
                    }},
                ]}},
                "open_areas": {"type": "array", "items": {"allOf": [
                    {"$ref": "#/definitions/envelope_box"},
                    {"required": ["type", "level"], "properties": {
                        "type": {"enum": ["roof_below", "unclassified"]},
                        "level": {"type": "integer", "minimum": 0},
                    }},
                ]}},
                "balconies": {"type": "array", "items": {"allOf": [
                    {"$ref": "#/definitions/envelope_box"},
                    {"required": ["room_id", "door_id", "guard_wall_ids", "configuration", "level"], "properties": {
                        "room_id": {"type": "string"}, "door_id": {"type": "string"},
                        "level": {"type": "integer", "minimum": 0},
                        "guard_wall_ids": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                        "configuration": {"enum": ["recessed", "projecting"]},
                    }},
                ]}},
                "facade": {"type": "object", "properties": {
                    "color": {"type": "string", "pattern": "^#[0-9A-Fa-f]{6}$"},
                    "material": {"type": "string"},
                    "details": {"type": "array", "items": {"allOf": [
                        {"$ref": "#/definitions/envelope_box"},
                        {"required": ["kind", "wall_id", "level"], "properties": {
                            "kind": {"enum": ["canopy", "fin", "sunshade", "sill", "lintel"]}, "wall_id": {"type": "string"},
                            "level": {"type": "integer", "minimum": 0},
                        }},
                    ]}},
                }},
            },
        },
        "exterior": {
            "type": "object",
            "properties": {
                "facade_style": {"type": "string"},
                "main_entrance": {"type": "object"},
                "frontage": {
                    "type": "object",
                    "properties": {
                        "sides": {"type": "array", "uniqueItems": True,
                                  "items": {"enum": ["front", "right", "back", "left"]}},
                        "gate": {"enum": ["none", "site", "integrated"]},
                        "connection": {"enum": ["plot", "house"]},
                        "height": {"type": "number", "minimum": .5, "maximum": 3},
                        "material": {"enum": ["concrete", "wall_brick", "wall_painted", "wall_wood"]},
                    }
                },
                "gate": {"type": "object"},
                "entrance_path": {"type": "object"},
                "boundary_wall": {"type": "object"},
                "driveway": {"type": "object"},
                "landscape": {"type": "object"}
            }
        },
        "validation": {
            "type": "object",
            "properties": {
                "status": {"type": "string"},
                "errors": {"type": "array", "items": {"type": "string"}},
                "warnings": {"type": "array", "items": {"type": "string"}},
                "checked_at": {"type": "string"}
            }
        }
    }
}


# Optional editor semantics preserve compatibility with existing v3 documents.
# Required root/room contracts above remain unchanged; existing metadata survives.
ARCHITECTURAL_SCHEMA_V3["definitions"] = {
    "envelope_box": {"type": "object", "required": ["position", "dimensions"], "properties": {
        "position": {"type": "object", "required": ["x", "y", "z"],
                     "properties": {axis: {"type": "number", "minimum": 0} for axis in ("x", "y", "z")}},
        "dimensions": {"type": "object", "required": ["width", "depth", "height"],
                       "properties": {span: {"type": "number", "exclusiveMinimum": 0}
                                      for span in ("width", "depth", "height")}},
    }},
    "editor_point": {"type": "object", "properties": {
        "x": {"type": "number"}, "y": {"type": "number"}, "z": {"type": "number"},
    }},
    "editor_wall": {"type": "object", "properties": {
        "id": {"type": "string"},
        "start": {"$ref": "#/definitions/editor_point"}, "end": {"$ref": "#/definitions/editor_point"},
        "thickness": {"type": "number", "minimum": .05, "maximum": .5},
        "room_ids": {"type": "array", "items": {"type": "string"}},
        "locked": {"type": "boolean"}, "load_bearing": {"type": "boolean"},
    }},
    "editor_opening": {"type": "object", "properties": {
        "id": {"type": "string"}, "wall_id": {"type": "string"}, "room_id": {"type": "string"},
        "connected_room_id": {"type": ["string", "null"]},
        "position": {"$ref": "#/definitions/editor_point"},
        "width": {"type": "number", "exclusiveMinimum": 0}, "height": {"type": "number", "exclusiveMinimum": 0},
        "sill_height": {"type": "number", "minimum": 0}, "wall_offset": {"type": "number", "minimum": 0},
        "hinge_side": {"type": "string", "enum": ["left", "right"]},
        "swing_direction": {"type": "string", "enum": ["inward", "outward"]}, "locked": {"type": "boolean"},
    }},
    "editor_stair": {"type": "object", "properties": {
        "id": {"type": "string"}, "position": {"$ref": "#/definitions/editor_point"},
        "start_side": {"type": "string", "enum": ["left", "right"]},
        "target_floor_id": {"type": ["string", "null"]}, "landing_opening_id": {"type": ["string", "null"]},
        "locked": {"type": "boolean"},
        "guard_edges": {"type": "array", "items": {
            "type": "object", "required": ["start", "end"], "properties": {
                key: {"$ref": "#/definitions/editor_point"} for key in ("start", "end")
            },
        }},
    }},
    "editor_furniture": {"type": "object", "properties": {
        "id": {"type": "string"}, "position": {"$ref": "#/definitions/editor_point"},
        "locked": {"type": "boolean"}, "group_id": {"type": ["string", "null"]},
        "flip_x": {"type": "boolean"}, "flip_y": {"type": "boolean"},
    }},
}
ARCHITECTURAL_SCHEMA_V3["properties"]["floors"]["items"]["properties"]["rooms"]["items"]["properties"]["locked"] = {"type": "boolean"}


def validate_schema_v3(doc: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Validates an architectural JSON document against Schema v3.0."""
    validator = Draft7Validator(ARCHITECTURAL_SCHEMA_V3)
    errors = []
    for err in validator.iter_errors(doc):
        path = ".".join(str(p) for p in err.path)
        errors.append(f"{path}: {err.message}" if path else err.message)
    return len(errors) == 0, errors
