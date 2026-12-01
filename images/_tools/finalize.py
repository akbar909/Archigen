"""Build the evidence index and tables from actual saved measurements."""
from pathlib import Path
import csv
import hashlib
import html
import json
import statistics
from datetime import datetime, timezone, timedelta

OUT = Path(__file__).resolve().parents[1]
def read(name):
    return json.loads((OUT / name).read_text(encoding="utf-8"))
def write(name, data):
    (OUT / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

FIGURES = [
    ("5_1_Prompt_vs_Plan.png", "Test 1", "Input requirements beside the generated single-storey plan and requested/generated room counts."),
    ("5_2_Compact_Plot.png", "Test 3", "Generated ground- and first-floor plans for the compact 25 x 40 ft north-facing plot."),
    ("5_3_Validation_Before_After.png", "Test 3, controlled fault", "One deliberately duplicated window produces a diagnostic; repair separates the openings and removes the diagnostic."),
    ("5_4_Exterior_3D.png", "Test 2", "Full-height two-storey Blender GLB with flat roof, walls, doors and windows in the application's exterior view."),
    ("5_7_Same_House_2D_3D.png", "Test 2", "Ground-floor 2D plan and the furnished 3D dollhouse exported from the same archived version."),
    ("A2_Single_Storey_Plan.png", "Test 1", "Generated 30 x 50 ft single-storey plan."),
    ("A3_Two_Storey_Ground.png", "Test 2", "Generated 40 x 60 ft ground floor with staircase."),
    ("A4_Two_Storey_First.png", "Test 2", "First floor of the same saved house, including its staircase opening."),
    ("A10_Generated_JSON.png", "Test 1", "JSON panel showing the beginning of the complete architectural JSON; the entire JSON is saved separately."),
    ("A11_Test_Suite_Output.png", "Existing suites", "Browser-rendered transcript of the actual Python and Node terminal output; original logs are included."),
]
manifest = read("manifest.json")
tests = read("logs/test_summary.json")
validation = read("logs/validation_cases.json")
timings = []
for name in ["logs/timings_backend.json", "logs/timings_blender.json", "logs/timings_browser.json"]:
    if (OUT / name).exists(): timings.extend(read(name))
with (OUT / "logs/timings.csv").open("w", newline="", encoding="utf-8") as h:
    writer = csv.DictWriter(h, fieldnames=["stage","test_id","run","seconds","status","notes"])
    writer.writeheader(); writer.writerows(timings)
groups = {}
for row in timings:
    if isinstance(row["seconds"], (int,float)) and row["status"] == "completed":
        groups.setdefault((row["stage"],row["test_id"]), []).append(row["seconds"])
with (OUT / "logs/timing_summary.csv").open("w", newline="", encoding="utf-8") as h:
    writer=csv.writer(h);writer.writerow(["stage","test_id","runs","mean_seconds","median_seconds","min_seconds","max_seconds"])
    for (stage,case),values in groups.items():
        writer.writerow([stage,case,len(values),statistics.mean(values),statistics.median(values),min(values),max(values)])

fps = read("logs/browser_fps.json") if (OUT / "logs/browser_fps.json").exists() else None
if fps:
    with (OUT / "logs/browser_fps.csv").open("w", newline="", encoding="utf-8") as h:
        keys=["run","mode","frames","seconds","fps","frame_ms_p50","frame_ms_p95"]
        writer=csv.DictWriter(h,fieldnames=keys);writer.writeheader();writer.writerows(fps["samples"])

results=["# Measured local results", "", "These are local stage measurements, not an authenticated live end-to-end evaluation.", "",
         "| Stage / input | Runs | Observed seconds | Mean seconds |", "|---|---:|---|---:|"]
for (stage,case),values in groups.items():
    results.append(f"| {stage} / {case} | {len(values)} | {', '.join(f'{v:.3f}' for v in values)} | {statistics.mean(values):.3f} |")
results.extend(["| AI response | 0 | Not measured: deterministic routes / post-AI seed | N/A |", "",
"GLB load includes page startup, local transfer, Draco decode and model setup. Load run 3 is retained to 0.01 s from the runner's console after a later comparison-view selector failed; see the raw timing notes. Blender measurements were taken during development activity, which may explain variability.", "",
"| Validation probe category | Observed count | Probes |", "|---|---:|---:|"])
for category,count in validation["counts"].items():results.append(f"| {category} | {count} | {3 if category=='valid_accepted' else 1} |")
results.extend(["", "These counts cover three generated plans and three controlled probes. They are not an estimate over a wider population. The deliberate window-overlap example has 1 client error before repair and 0 after repair.", ""])
if fps:
    results.extend([f"Device: **{fps['cpu']}**, {fps['ram_gib']} GiB RAM, {fps['logical_cores']} logical cores, Windows {fps['release']}.", "",
      f"Browser: **{fps['browser']}**. Renderer: **{fps['renderer']['renderer']}**. WebGL canvas: {fps['renderer']['width']} x {fps['renderer']['height']}.", "",
      "| Sample | Frames | Duration (s) | FPS |", "|---|---:|---:|---:|"])
    for sample in fps["samples"]:results.append(f"| {sample['run']} | {sample['frames']} | {sample['seconds']:.3f} | {sample['fps']:.2f} |")
    results.extend(["", "Conditions: stationary dollhouse view, both storeys and roof visible, full furnished 58 MB Blender GLB, headless Chrome. These FPS samples describe that exact view and machine; the final cutaway screenshot uses the same model with the upper floor and roof hidden.", ""])
results.extend([f"Existing test suites: **{tests['backend']['passed']} backend + {tests['frontend']['passed']} frontend = {tests['backend']['passed']+tests['frontend']['passed']} passed**, with no failures or skipped tests.", "",
"Local archive completion: **4/4 final documented cases**. Stage repeats: **9/9 layouts**, **3/3 Blender exports**, **3/3 model loads**. Three preliminary rejections are separately disclosed in run_outcomes.json. These denominators apply to final documented inputs only.", "",
"**Live authenticated end-to-end completed/attempted rate: not measured. AI response time: not measured.** Do not substitute the local archive completion count for the live application rate.", ""])
(OUT/"logs/RESULTS.md").write_text("\n".join(results),encoding="utf-8")

outcomes = {"scope": "Local archived outputs and stage benchmarks; not a live authenticated application end-to-end study.",
    "final_archived_layout_cases": {"completed":4,"attempted":4,"rate":1.0,"case_ids":[p["id"] for p in manifest["projects"]]},
    "layout_benchmark_runs": {"completed":sum(r["status"]=="completed" for r in timings if r["stage"]=="layout_processing"),"attempted":sum(r["stage"]=="layout_processing" for r in timings)},
    "blender_benchmark_runs": {"completed":sum(r["status"]=="completed" for r in timings if r["stage"]=="blender_generation"),"attempted":sum(r["stage"]=="blender_generation" for r in timings)},
    "browser_load_runs": {"completed":sum(r["status"]=="completed" for r in timings if r["stage"]=="glb_load"),"attempted":sum(r["stage"]=="glb_load" for r in timings)},
    "live_end_to_end_success_rate": {"status":"not_measured","completed":None,"attempted":None,
      "reason":"No authenticated prompt-to-MongoDB-to-Gemini-to-Blender-to-browser experiment was run. Local archives must not be reported as live end-to-end successes."},
    "preparation_rejections": [
      {"case":"initial Test 1 north-facing room programme","count":2,"reason":"The packed ground floor has no usable north-facing entrance into a living room, foyer, or circulation space.","resolution":"Test 1 orientation was unspecified in the supplied brief; final documented prompt uses south."},
      {"case":"window move with a room selection","count":1,"reason":"The selection dispatcher interpreted the room selection as a room edit and rejected the unsupported instruction.","resolution":"Selected that bedroom's window explicitly and used the window edit dispatcher."}
    ],
    "note":"Preparation rejections are disclosed separately; final-case and benchmark denominators describe the final documented inputs. Do not combine these into a claimed live end-to-end rate."}
write("logs/run_outcomes.json",outcomes)

model_dir=OUT / "projects/test_2_two_storey"
if (model_dir / "model.glb").exists():
    write("projects/test_2_two_storey/provenance.json", {
      "project":"test_2_two_storey","local_version":1,
      "design_sha256":hashlib.sha256((model_dir/"design.json").read_bytes()).hexdigest(),
      "blender_input_sha256":hashlib.sha256((model_dir/"blender_input.json").read_bytes()).hexdigest(),
      "model_audit":read("projects/test_2_two_storey/model_audit.json"),
      "figures":["5_4_Exterior_3D.png","5_7_Same_House_2D_3D.png"],
      "note":"Both views use this exact design. The screenshot harness marks it approved in memory and attaches this GLB URL; geometry is unchanged."})
with (OUT/"figure_index.csv").open("w",newline="",encoding="utf-8") as h:
    writer=csv.writer(h);writer.writerow(["filename","case","suggested_caption","final_thesis_number"])
    for file,case,caption in FIGURES:writer.writerow([file,case,caption,"Pending existing Chapter 5 figure order" if file.startswith("5_") else "Appendix A"])

lines = ["# ArchiGen generated thesis evidence", "", f"Generated {datetime.now(timezone(timedelta(hours=5))).strftime('%d %B %Y')} (Asia/Karachi).", "",
"Open **index.html** to browse the images and download each project's JSON. The top-level PNG names match your requested names. Your already-completed Chapter 4 screenshots and A1/A5/A6/A7/A8/A9 were not duplicated.", "",
"## Generated files", "", "| File | Case | Contents |", "|---|---|---|"]
for file,case,caption in FIGURES:lines.append(f"| [{file}]({file}) | {case} | {caption} |")
lines.extend(["", "The complete Test 1 JSON is also available directly as [A10_Generated_JSON.json](A10_Generated_JSON.json). No screenshot is needed to access the actual data.", "",
"## Four separate local project archives", "",
"Each directory contains the exact prompt, canonical design.json, room list, validation report and Blender adapter input. Test 4 additionally contains before.json and the selection-scoped edit report. Test 2 includes the generated 58 MB model.glb and its inventory audit.", ""])
for p in manifest["projects"]:lines.append(f"- [{p['name']}]({p['directory']}/design.json) — [prompt]({p['directory']}/prompt.txt).")
lines.extend(["", "These are **local archives in this folder**, not projects inserted into the application's MongoDB dashboard.", "", "## Generation method and assumptions", "",
manifest["assumptions"], "", "Tests 1 and 2 use the production generate_home_design structured-prompt route, which bypasses Gemini. Test 3 uses the production post-AI normalization and compact layout solver with an empty seed, as the existing regression fixture does; it is not evidence of an AI response. Test 4 uses the production selection-scoped refinement dispatcher. No live Gemini requests were made.", "",
"The screenshots render the repository's real React floor-plan editor, JSON viewer and Three.js model viewer. A small evidence header supplies the test identity. The 3D capture uses local lights in place of the remote HDR environment to avoid an external image dependency. The diagnostic messages are the real client validator output. The before/after test deliberately adds one overlapping window: client diagnostics are 1 error before and 0 afterward.", "",
"Backend-valid does not imply a warning-free client view: the unmodified client also reports furnishing/minimum-size warnings for Tests 1 and 2. These have not been hidden in the captures. The compact validation example is free of other client issues.", "",
"A11 is a browser-rendered transcript of the actual terminal output, not a capture of a native PowerShell window. The raw logs and exact commands are supplied if a native terminal screenshot is required.", "",
"## Chapter 5 tables and logs", "", "- [All individual timing runs](logs/timings.csv) and [timing summary](logs/timing_summary.csv).", "- [Validation counts](logs/validation_counts.csv) and [case evidence](logs/validation_cases.json).", "- [Device and renderer details, plus measured FPS](logs/browser_fps.json), [FPS table](logs/browser_fps.csv).", "- [Run outcomes and disclosed preparation rejections](logs/run_outcomes.json).", "- [Backend test output](logs/backend_tests.log), [frontend test output](logs/frontend_tests.log), and [test summary](logs/test_summary.json).", "",
f"Existing suites: **{tests['backend']['passed']} backend tests passed; {tests['frontend']['passed']} frontend tests passed; no failures**.", "",
"Timing observations are measurements on the local development workstation, not controlled performance claims. Background work and cold/warm caches can affect the results. GLB load timing includes page startup, local transfer, Draco decode, model setup and the rendered-ready callback; it is not network download time alone.", "",
"AI response timing is **not measured / not applicable to the deterministic route**. The live authenticated end-to-end success rate is **not measured**; do not present the local 4/4 archived cases as that rate. Actual stage completion counts are recorded separately.", "",
"## Figure numbering", "",
"The requested filenames are retained as stable asset names. Final Chapter 5 caption numbers and later cross-references depend on the existing chapter's figure order, which is not included in this workspace. figure_index.csv supplies captions and marks final thesis numbers as pending. No thesis document or existing caption was modified.", "",
"## Reproduce", "", "From the repository root:", "", "```powershell", "& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py designs", "& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py tests", "& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py blender", "node images/_tools/capture.mjs plans", "node images/_tools/capture.mjs models", "& backend/.venv/Scripts/python.exe -B images/_tools/finalize.py", "```", "", "The browser capture needs installed frontend dependencies, Chrome or Edge, and permission to start browser/compiler subprocesses. Blender uses the installed Blender 5.1 executable. No application source files were changed.", ""])
(OUT/"README.md").write_text("\n".join(lines),encoding="utf-8")

cards = "".join(f'<article><a href="{file}"><img src="{file}" loading="lazy" alt="{html.escape(caption)}"></a><div><b>{html.escape(file)}</b><p>{html.escape(caption)}</p><a href="{file}" download>Open / save full resolution</a></div></article>' for file,_,caption in FIGURES)
projects="".join(f'<li><b>{html.escape(p["name"])}</b> — <a href="{p["directory"]}/design.json">Full JSON</a> · <a href="{p["directory"]}/prompt.txt">Prompt</a> · <a href="{p["directory"]}/room_list.json">Rooms</a></li>' for p in manifest["projects"])
page=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>ArchiGen thesis evidence</title><style>*{{box-sizing:border-box}}body{{margin:0;background:#101722;color:#e7eef7;font:16px/1.65 Arial,sans-serif}}main{{max-width:1400px;margin:auto;padding:38px 26px}}h1{{margin:0 0 10px}}h2{{font-size:22px;margin-top:34px}}a{{color:#77ddd0}}.intro{{max-width:960px;color:#b9c9dd}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(460px,1fr));gap:22px}}article{{border:1px solid #35445a;border-radius:12px;overflow:hidden;background:#172335}}article img{{width:100%;height:320px;object-fit:contain;display:block;background:#0d131c}}article div{{padding:18px}}article p{{font-size:14px;color:#bdccdd;margin:8px 0}}li{{margin-bottom:12px}}code{{color:#9ee4da}}@media(max-width:600px){{.grid{{grid-template-columns:1fr}}article img{{height:auto}}}}</style></head><body><main><h1>ArchiGen thesis evidence</h1><p class="intro">Missing Chapter 5 and appendix figures, generated from the actual layout pipeline and Blender export. Click an image for full resolution. Four separate local archives preserve the prompts and JSON.</p><p><a href="README.md">Read methods, assumptions and numbering notes</a> · <a href="figure_index.csv">Figure captions table</a> · <a href="A10_Generated_JSON.json">Test 1 full JSON</a></p><h2>Generated figures</h2><div class="grid">{cards}</div><h2>Project JSON and prompts</h2><ul>{projects}</ul><h2>Measured results and test logs</h2><p>{tests['backend']['passed']} backend tests passed; {tests['frontend']['passed']} frontend tests passed.</p><p><a href="logs/timings.csv">Individual timings</a> · <a href="logs/timing_summary.csv">Timing summary</a> · <a href="logs/validation_counts.csv">Validation counts</a> · <a href="logs/browser_fps.json">Device / FPS</a> · <a href="logs/run_outcomes.json">Run outcomes</a></p><p class="intro">These are local archives, not MongoDB dashboard projects. AI response timing and the live authenticated end-to-end rate were not measured. The terminal figure renders the genuine saved runner transcripts. Requested filenames are retained; final thesis caption numbering awaits the existing Chapter 5 figure order.</p></main></body></html>'''
(OUT/"index.html").write_text(page,encoding="utf-8")
assert all((OUT/f).exists() for f,_,_ in FIGURES), "One or more required figures are missing"
print(f"Index ready: {len(FIGURES)} figures, {len(manifest['projects'])} archives, {len(timings)} timing rows")
