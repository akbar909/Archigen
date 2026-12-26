"""Repeatable, offline checks. Each generated JSON record is a review candidate only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.architectural_preflight import validate_and_repair_design
from utils.architectural_schema_v3 import validate_schema_v3
from utils.blender_service import adapt_gemini_to_blender_layout
from utils.layout_engine import ArchitecturalLayoutEngine
from utils.frontage import COMPASS, SIDES
from utils.design_quality import reference_index

CASES = [
    ("open", [], "none", "plot"), ("gate", [], "site", "plot"),
    ("front", ["front"], "site", "plot"), ("sides", ["left", "right"], "site", "plot"),
    ("courtyard", ["front", "left", "right"], "site", "house"),
    ("integrated", ["left"], "integrated", "plot"), ("closed", list(SIDES), "site", "plot"),
    ("custom", ["right", "back"], "none", "plot"),
]


def evaluate(case, road, floors, plot, config, output):
    required = [dict(type=kind, id=f"r{level}_{i}", floor=level, strict_floor=True)
                for level, kinds in enumerate(floors) for i,kind in enumerate(kinds)]
    request = dict(orientation=road, floors=len(floors), plot=dict(width=plot[0], depth=plot[1]),
                   strict_floor_program=True, strict_room_program=True, rooms=required, frontage=config)
    start = time.monotonic()
    doc = ArchitecturalLayoutEngine(unit="meters").generate_layout(request)
    doc, report = validate_and_repair_design(doc)
    valid, errors = validate_schema_v3(doc)
    if not valid or report["critical_errors"]:
        raise ValueError(errors + report["critical_errors"])
    for level, kinds in enumerate(floors):
        observed = Counter(r["type"] for r in doc["floors"][level]["rooms"])
        if Counter(kinds) != observed - Counter({"hallway": observed["hallway"], "stair_lobby": observed["stair_lobby"]}):
            raise ValueError(f"Room mismatch on floor {level}: {observed}")
    layout = adapt_gemini_to_blender_layout(doc, project_id="benchmark", version_num=1)
    ext = doc["exterior"]
    if layout["exterior"] != ext or bool(config["sides"]) != bool(ext["boundary_wall"]["segments"]):
        raise ValueError("Exterior mismatch")
    if ext["gate"]["enabled"] != (config["gate"] != "none"):
        raise ValueError("Gate mismatch")
    if len(doc["furniture"]) > layout["expected_inventory"]["furniture_count"]:
        raise ValueError("Missing furniture")
    result = dict(case=case, seconds=round(time.monotonic()-start, 3), warnings=report["warnings"],
                  furniture=len(doc["furniture"]), walls=len(ext["boundary_wall"]["segments"]),
                  **doc["architecture"]["quality"])
    if output:
        record = dict(requirements=request, design=doc, review="pending", split="test", family=case.split("-")[0])
        (output / f"{case}.json").write_text(json.dumps(record), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        args.output.mkdir(exist_ok=True, parents=True)
    cases = [(f"street-{road}-{name}", road, [["living_room"]], (10, 12),
              dict(sides=sides, gate=gate, connection=join)) for road in COMPASS for name,sides,gate,join in CASES]
    cases.extend([
        ("compact", "south", [["living_room","kitchen"],["bedroom","bathroom"]], (9,12), dict(sides=[], gate="none")),
        ("family", "south", [["living_room","kitchen","bedroom","bathroom"]], (12,16), dict(sides=["left","right"],gate="site")),
        ("parking", "south", [["living_room","garage","bedroom","kitchen","bathroom"]], (18,20), dict(sides=list(SIDES),gate="site")),
    ])
    for w, d in ((11, 11), (12, 15), (14, 18), (16, 20)):
        cases.append((f"bedrooms-{w}x{d}", "south",
                      [["living_room","kitchen","master_bedroom","bedroom","bathroom"]], (w, d),
                      dict(sides=["front","left","right"], gate="site", connection="house")))
    runs = []
    for case in cases:
        try:
            runs.append(evaluate(*case, args.output))
        except ValueError as exc:
            runs.append(dict(case=case[0], error=str(exc)))
    failures = [r for r in runs if "error" in r]
    summary = dict(total=len(runs), failed=failures, warnings=sum(len(r.get("warnings",[])) for r in runs),
                   matched=sum(bool(r.get("references")) for r in runs),
                   ranked=sum(r.get("feasible_candidates",0)>1 for r in runs),
                   indexed=len(reference_index().get("plans", [])))
    if args.output:
        (args.output / "report.json").write_text(json.dumps(dict(summary=summary, cases=runs), indent=2), encoding="utf-8")
    print(json.dumps(summary))
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
