"""Generate reproducible thesis artefacts with the existing ArchiGen pipeline.

Run from the repository root with backend/.venv/Scripts/python.exe -B
images/_tools/generate_evidence.py [designs|blender|tests].
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import time
import unittest
from datetime import datetime, timezone, timedelta

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "images"
sys.path.insert(0, str(ROOT / "backend"))
from utils.architectural_preflight import validate_and_repair_design
from utils.architectural_refinement import apply_layout_refinement
from utils.blender_service import adapt_gemini_to_blender_layout
from utils.gemini import generate_home_design
from utils.gemini_normalization import _normalize_design
from utils.wizard_constraints import build_prompt_layout_constraints

PAKISTAN = timezone(timedelta(hours=5))
CASES = [
    {"id": "test_1_single_storey", "name": "Test 1 - Single-storey 30 x 50 ft", "width_ft": 30, "depth_ft": 50,
     "floors": 1, "orientation": "south", "rooms": "1 living room on ground floor at front, 1 dining room on ground floor, 1 kitchen on ground floor at back, 2 bedrooms on ground floor, 1 bathroom on ground floor"},
    {"id": "test_2_two_storey", "name": "Test 2 - Two-storey 40 x 60 ft with stairs", "width_ft": 40, "depth_ft": 60,
     "floors": 2, "orientation": "south", "rooms": "1 living room on ground floor at front, 1 dining room on ground floor, 1 kitchen on ground floor at back, 1 bedroom on ground floor, 1 bathroom on ground floor, 2 bedrooms on first floor, 1 bathroom on first floor, 1 living room on first floor, 1 balcony on first floor at front"},
    {"id": "test_3_compact_north", "name": "Test 3 - Compact north-facing 25 x 40 ft", "width_ft": 25, "depth_ft": 40,
     "floors": 2, "orientation": "north", "rooms": "Ground: living, dining, kitchen, guest bedroom, shared bathroom. First: two bedrooms, shared bathroom, family lounge, balcony."},
]


def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prompt_for(case):
    if case["id"] == "test_3_compact_north":
        return ("Design a modern double storey home on a 25 x 40 ft plot, with the entrance facing north.\n\n"
                "Ground floor: a living room, compact dining area, kitchen, 1 shared bathroom, and a small guest bedroom.\n\n"
                "First floor: 2 bedrooms, 1 shared bathroom, a small family lounge, and a front balcony.\n\n"
                "Include a compact U-shaped staircase with a landing and at least 3 ft clear width. "
                "Align the staircase and its opening between floors, provide clear access on both levels, and keep furniture away from the stairs. "
                "Align bathrooms vertically where practical.\n\n"
                "Use practical room sizes, minimal corridors, exterior windows, and appropriately scaled furniture. "
                "Ensure every room is accessible without passing through another bedroom. Avoid overlapping rooms, furniture, and door swings.")
    return (f"Design a house on a {case['width_ft']} x {case['depth_ft']} ft {case['orientation']}-facing plot with "
            f"{case['floors']} floors total. Road access from front.\n"
            f"Rooms: {case['rooms']}.\n"
            "Architectural style: modern. Roof: flat. Exterior color: white. Wall material: plaster. "
            "Interior style: contemporary. Flooring: tile. Furniture: fully furnished. "
            "Design priority: balanced. Budget: standard.")


def room_rows(design):
    return [{"floor": f["level"], "id": r["id"], "name": r.get("name", r["type"]), "type": r["type"],
             "width_m": r["dimensions"]["width"], "depth_m": r["dimensions"]["depth"]}
            for f in design["floors"] for r in f["rooms"]]


def glb_document(path):
    with open(path, "rb") as handle:
        magic, version, length = struct.unpack("<4sII", handle.read(12))
        assert magic == b"glTF" and version == 2
        while handle.tell() < length:
            size, kind = struct.unpack("<II", handle.read(8))
            block = handle.read(size)
            if kind == 0x4E4F534A:
                return json.loads(block.decode("utf-8").rstrip(" \t\r\n\0"))
    raise ValueError("GLB has no JSON chunk")


def generate_designs():
    manifest = {"generated_at": datetime.now(PAKISTAN).isoformat(), "projects": [],
                "generation_route": "Production structured-prompt generation (Tests 1/2), post-AI compact layout normalization with an empty seed (Test 3), selection-scoped window refinement (Test 4)",
                "ai_requests": 0,
                "storage": "Local project archives in images/projects; not inserted into the MongoDB dashboard",
                "assumptions": "The supplied brief specified plot sizes and storeys but no full room lists. Complete prompts record the chosen programmes. Tests 1/2 face south (unspecified in brief). Test 3 uses the repository's existing compact two-storey north-facing test prompt. Its design is produced by the actual post-AI normalization/layout pipeline with an empty seed; no AI response is claimed."}
    timings = []
    for case in CASES:
        directory = OUT / "projects" / case["id"]
        directory.mkdir(parents=True, exist_ok=True)
        prompt = prompt_for(case)
        (directory / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
        constraints = build_prompt_layout_constraints(prompt)
        if case["id"] != "test_3_compact_north":
            assert constraints and constraints["source"] == "structured_prompt", case["id"]
        save_json(directory / "parsed_constraints.json", constraints)
        design = None
        for run in range(1, 4):
            start = time.perf_counter()
            design = (_normalize_design({"style": "modern", "rooms": []}, prompt)
                      if case["id"] == "test_3_compact_north" else generate_home_design(prompt))
            elapsed = time.perf_counter() - start
            timings.append({"stage": "layout_processing", "test_id": case["id"], "run": run, "seconds": elapsed,
                            "status": "completed", "notes": "Post-AI normalization with empty seed; deterministic layout and validation; no AI request" if case["id"] == "test_3_compact_north" else "Structured prompt parse + deterministic layout + normalization + validation; no AI request"})
        design["project"]["name"] = case["name"]
        design["project"]["display_unit"] = "ft"
        canonical, report = validate_and_repair_design(design, repair=True)
        if report["critical_errors"]:
            raise RuntimeError(f"{case['id']}: {report['critical_errors']}")
        canonical["layout_approved"] = False
        save_json(directory / "design.json", canonical)
        save_json(directory / "validation.json", report)
        save_json(directory / "room_list.json", room_rows(canonical))
        save_json(directory / "blender_input.json", adapt_gemini_to_blender_layout(canonical, project_id=case["id"], version_num=1))
        manifest["projects"].append({**case, "prompt": prompt, "directory": f"projects/{case['id']}", "version": 1,
                                     "validation_status": report["status"], "rooms": len(canonical["rooms"])})
        print(f"{case['id']}: {len(canonical['rooms'])} rooms, {len(canonical['floors'])} floor(s), validation {report['status']}", flush=True)

    # A selected-bedroom edit uses the actual selection-scoped refinement dispatcher.
    base = load_json(OUT / "projects/test_1_single_storey/design.json")
    edited = None
    for floor in base["floors"]:
        bedrooms = [r for r in floor["rooms"] if r["type"] in {"bedroom", "master_bedroom"}]
        for bedroom in bedrooms:
            window = next((w for w in floor["windows"] if w.get("room_id") == bedroom["id"]), None)
            if window is None:
                continue
            for direction in ("right", "left"):
                prompt = f"Move the selected window 0.5 ft {direction}."
                selection = {"type": "window", "id": window["id"], "floor_id": floor["id"]}
                edited, report = apply_layout_refinement(base, prompt, selection=selection)
                if edited is not None and not report.get("errors"):
                    break
            if edited is not None and not report.get("errors"):
                break
        if edited is not None and not report.get("errors"):
            break
    if edited is None or report.get("errors"):
        raise RuntimeError(f"Window edit failed: {report}")
    identifier = "test_4_bedroom_window_edit"
    directory = OUT / "projects" / identifier
    directory.mkdir(parents=True, exist_ok=True)
    edited["project"]["name"] = "Test 4 - Selected bedroom window move"
    edited["layout_approved"] = False
    save_json(directory / "before.json", base)
    save_json(directory / "design.json", edited)
    save_json(directory / "edit_report.json", {"prompt": prompt, "selection": selection, "bedroom_id": bedroom["id"], **report})
    save_json(directory / "validation.json", edited.get("generation_validation", {}))
    save_json(directory / "room_list.json", room_rows(edited))
    save_json(directory / "blender_input.json", adapt_gemini_to_blender_layout(edited, project_id=identifier, version_num=1))
    (directory / "prompt.txt").write_text(prompt + "\n", encoding="utf-8")
    manifest["projects"].append({"id": identifier, "name": edited["project"]["name"], "prompt": prompt,
                                 "directory": f"projects/{identifier}", "base_project": "test_1_single_storey", "version": 1,
                                 "selection": selection, "validation_status": edited.get("generation_validation", {}).get("status")})
    print(f"{identifier}: {report['changes']}", flush=True)

    compact = load_json(OUT / "projects/test_3_compact_north/design.json")
    conflict = copy.deepcopy(compact)
    floor = conflict["floors"][0]
    # Deliberately duplicate one exterior window at the same location: a controlled repair test.
    original = floor["windows"][0]
    extra = copy.deepcopy(original)
    extra["id"] = "thesis_deliberate_overlapping_window"
    floor["windows"].append(extra)
    conflict["windows"] = [w for f in conflict["floors"] for w in f["windows"]]
    repaired, repair_report = validate_and_repair_design(conflict, repair=True)
    assert repair_report["repairs"] and not repair_report["critical_errors"], repair_report
    save_json(OUT / "validation/conflict_before.json", conflict)
    save_json(OUT / "validation/conflict_after.json", repaired)
    save_json(OUT / "validation/repair_report.json", repair_report)
    evidence = []
    for case in CASES:
        d = load_json(OUT / "projects" / case["id"] / "design.json")
        _, result = validate_and_repair_design(d, repair=True)
        evidence.append({"case": case["id"], "category": "valid_accepted", "accepted": not result["critical_errors"], "critical_errors": result["critical_errors"]})
    evidence.append({"case": "controlled_duplicate_window", "category": "repairable_corrected", "accepted": not repair_report["critical_errors"], "repairs": repair_report["repairs"]})
    _, invalid = validate_and_repair_design({"schema_version": "3.0", "floors": []}, repair=True)
    evidence.append({"case": "controlled_missing_floors", "category": "unrepairable_rejected", "rejected": bool(invalid["critical_errors"]), "critical_errors": invalid["critical_errors"]})
    preserved = copy.deepcopy(base)
    # Mark an existing valid furniture location as the user's placement and compare exact transform values.
    item = preserved["floors"][0]["furniture"][0]
    item["user_placed"] = True
    before = copy.deepcopy({k: item.get(k) for k in ("position", "rotation", "dimensions")})
    after_doc, preserved_report = validate_and_repair_design(preserved, repair=True)
    after_item = next(i for f in after_doc["floors"] for i in f["furniture"] if i["id"] == item["id"])
    after = {k: after_item.get(k) for k in ("position", "rotation", "dimensions")}
    evidence.append({"case": "valid_furniture_user_placement", "category": "user_placements_preserved", "preserved": before == after,
                     "item_id": item["id"], "before": before, "after": after, "critical_errors": preserved_report["critical_errors"]})
    counts = {"valid_accepted": sum(e["category"] == "valid_accepted" and e.get("accepted", False) for e in evidence),
              "repairable_corrected": int(not repair_report["critical_errors"]), "unrepairable_rejected": int(bool(invalid["critical_errors"])),
              "user_placements_preserved": int(before == after)}
    save_json(OUT / "logs/validation_cases.json", {"scope": "Three generated plans plus three controlled validation probes; categories are probe counts, not a representative population", "counts": counts, "cases": evidence})
    with (OUT / "logs/validation_counts.csv").open("w", newline="", encoding="utf-8") as h:
        writer = csv.writer(h); writer.writerow(["category", "observed_count", "probes"])
        for category, count in counts.items(): writer.writerow([category, count, 3 if category == "valid_accepted" else 1])
    timings.append({"stage": "ai_response", "test_id": "all", "run": "", "seconds": None, "status": "not_applicable",
                    "notes": "Tests 1/2 use the structured route that bypasses Gemini; Test 3 uses an empty-seed post-AI layout fixture. No AI response timing was measured."})
    save_json(OUT / "logs/timings_backend.json", timings)
    save_json(OUT / "manifest.json", manifest)
    save_json(OUT / "A10_Generated_JSON.json", base)


def generate_blender(blender):
    rows = []
    # Three repeat measurements on the same two-storey saved version.
    for run in range(1, 4):
        case_id = "test_2_two_storey"
        directory = OUT / "projects" / case_id
        model_path = directory / ("model.glb" if run == 1 else f"benchmark_run_{run}.glb")
        log_path = OUT / "logs" / f"blender_{case_id}_run_{run}.log"
        process_env = os.environ.copy()
        temp_dir = OUT / "_tools/temp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        process_env.update(TEMP=str(temp_dir), TMP=str(temp_dir), TMPDIR=str(temp_dir), PYTHONDONTWRITEBYTECODE="1")
        command = [str(blender), "--background", "--factory-startup", "--python-exit-code", "1", "--python", str(ROOT / "blender/scripts/generate_house.py"),
                   "--", "--input", str(directory / "blender_input.json"), "--output", str(model_path)]
        print(f"Blender two-storey run {run}/3 started", flush=True)
        start = time.perf_counter()
        with log_path.open("w", encoding="utf-8") as log:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, env=process_env, timeout=630)
        elapsed = time.perf_counter() - start
        status = "completed" if result.returncode == 0 and model_path.exists() else "failed"
        model_check = {}
        if status == "completed":
            document = glb_document(model_path)
            expected = load_json(directory / "blender_input.json")["expected_inventory"]["furniture_ids"]
            actual = {str(n.get("extras", {}).get("archgen_instance_id")) for n in document["nodes"]
                      if n.get("extras", {}).get("archgen_entity_type") == "furniture"}
            model_check = {"bytes": model_path.stat().st_size, "node_count": len(document["nodes"]),
                           "expected_furniture": len(expected), "missing_furniture_ids": sorted(set(map(str, expected)) - actual),
                           "sha256": hashlib.sha256(model_path.read_bytes()).hexdigest()}
            if model_check["missing_furniture_ids"]: status = "failed_inventory"
            save_json(directory / ("model_audit.json" if run == 1 else f"benchmark_run_{run}_audit.json"), model_check)
        rows.append({"stage": "blender_generation", "test_id": case_id, "run": run, "seconds": elapsed,
                     "status": status, "notes": "Local Blender, full asset import and GLB export, same saved input"})
        save_json(OUT / "logs/timings_blender.json", rows)
        print(f"Blender run {run}: {status}, {elapsed:.2f}s, {model_check}", flush=True)
        if status != "completed":
            raise RuntimeError(f"Blender failed; see {log_path}")
        # Keep audits and timings but discard our byte-identical repeat export.
        if run > 1 and model_check["sha256"] == load_json(directory / "model_audit.json")["sha256"]:
            assert model_path.resolve().parent == directory.resolve()
            model_path.unlink()


def run_tests(frontend_only=False):
    logs = OUT / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    unittest_path = logs / "backend_tests.log"
    start = time.perf_counter()
    if not frontend_only:
        with unittest_path.open("w", encoding="utf-8") as h:
            h.write("ArchiGen backend unittest discovery\nCommand: backend/.venv/Scripts/python.exe -B -m unittest discover -s backend/tests -p test_*.py -v\n\n")
            h.flush()
            result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "backend/tests", "-p", "test_*.py", "-v"], cwd=ROOT,
                                    stdout=h, stderr=subprocess.STDOUT, timeout=420)
        backend_result = result.returncode
        backend_seconds = time.perf_counter() - start
    else:
        prior = load_json(logs / "test_summary.json")["backend"]
        backend_result, backend_seconds = prior["returncode"], prior["seconds"]
    output = unittest_path.read_text(encoding="utf-8")
    matches = re.findall(r"Ran (\d+) tests? in ([\d.]+)s", output)
    count = int(matches[-1][0]) if matches else 0
    skipped_match = re.search(r"skipped=(\d+)", output)
    skipped = int(skipped_match[1]) if skipped_match else 0
    failure_count = sum(int(m) for m in re.findall(r"(?:failures|errors)=(\d+)", output[-2500:]))
    # Run all existing pure JavaScript unit test files in one genuine node:test run.
    frontend_files = sorted((ROOT / "frontend/tests").glob("*.test.mjs"))
    node_log = logs / "frontend_tests.log"
    start = time.perf_counter()
    with node_log.open("w", encoding="utf-8") as h:
        h.write("ArchiGen frontend node:test\nCommand: node --test frontend/tests/*.test.mjs\n\n"); h.flush()
        node_result = subprocess.run(["node", "--test", "--test-reporter=tap", *map(str, frontend_files)], cwd=ROOT, stdout=h, stderr=subprocess.STDOUT, timeout=120)
    node_output = node_log.read_text(encoding="utf-8")
    passed = re.search(r"(?:# |\u2139 )pass (\d+)", node_output)
    failed = re.search(r"(?:# |\u2139 )fail (\d+)", node_output)
    summary = {"backend": {"returncode": backend_result, "tests": count, "passed": count - skipped - failure_count,
                            "skipped": skipped, "failures_and_errors": failure_count, "seconds": backend_seconds},
               "frontend": {"returncode": node_result.returncode, "passed": int(passed[1]) if passed else None,
                            "failed": int(failed[1]) if failed else None, "seconds": time.perf_counter() - start},
               "backend_terminal_tail": output[-5000:], "frontend_terminal_tail": node_output[-2200:]}
    save_json(logs / "test_summary.json", summary)
    print(json.dumps({k: v for k, v in summary.items() if not k.endswith("tail")}, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["designs", "blender", "tests", "frontend-tests"])
    parser.add_argument("--blender", default="C:/Program Files/Blender Foundation/Blender 5.1/blender.exe")
    args = parser.parse_args()
    (OUT / "logs").mkdir(parents=True, exist_ok=True)
    if args.stage == "designs": generate_designs()
    elif args.stage == "blender": generate_blender(args.blender)
    else: run_tests(frontend_only=args.stage == "frontend-tests")
