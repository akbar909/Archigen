# ArchiGen generated thesis evidence

Generated 15 November 2026 (Asia/Karachi).

Open **index.html** to browse the images and download each project's JSON. The top-level PNG names match your requested names. Your already-completed Chapter 4 screenshots and A1/A5/A6/A7/A8/A9 were not duplicated.

## Generated files

| File | Case | Contents |
|---|---|---|
| [5_1_Prompt_vs_Plan.png](5_1_Prompt_vs_Plan.png) | Test 1 | Input requirements beside the generated single-storey plan and requested/generated room counts. |
| [5_2_Compact_Plot.png](5_2_Compact_Plot.png) | Test 3 | Generated ground- and first-floor plans for the compact 25 x 40 ft north-facing plot. |
| [5_3_Validation_Before_After.png](5_3_Validation_Before_After.png) | Test 3, controlled fault | One deliberately duplicated window produces a diagnostic; repair separates the openings and removes the diagnostic. |
| [5_4_Exterior_3D.png](5_4_Exterior_3D.png) | Test 2 | Full-height two-storey Blender GLB with flat roof, walls, doors and windows in the application's exterior view. |
| [5_7_Same_House_2D_3D.png](5_7_Same_House_2D_3D.png) | Test 2 | Ground-floor 2D plan and the furnished 3D dollhouse exported from the same archived version. |
| [A2_Single_Storey_Plan.png](A2_Single_Storey_Plan.png) | Test 1 | Generated 30 x 50 ft single-storey plan. |
| [A3_Two_Storey_Ground.png](A3_Two_Storey_Ground.png) | Test 2 | Generated 40 x 60 ft ground floor with staircase. |
| [A4_Two_Storey_First.png](A4_Two_Storey_First.png) | Test 2 | First floor of the same saved house, including its staircase opening. |
| [A10_Generated_JSON.png](A10_Generated_JSON.png) | Test 1 | JSON panel showing the beginning of the complete architectural JSON; the entire JSON is saved separately. |
| [A11_Test_Suite_Output.png](A11_Test_Suite_Output.png) | Existing suites | Browser-rendered transcript of the actual Python and Node terminal output; original logs are included. |

The complete Test 1 JSON is also available directly as [A10_Generated_JSON.json](A10_Generated_JSON.json). No screenshot is needed to access the actual data.

## Four separate local project archives

Each directory contains the exact prompt, canonical design.json, room list, validation report and Blender adapter input. Test 4 additionally contains before.json and the selection-scoped edit report. Test 2 includes the generated 58 MB model.glb and its inventory audit.

- [Test 1 - Single-storey 30 x 50 ft](projects/test_1_single_storey/design.json) — [prompt](projects/test_1_single_storey/prompt.txt).
- [Test 2 - Two-storey 40 x 60 ft with stairs](projects/test_2_two_storey/design.json) — [prompt](projects/test_2_two_storey/prompt.txt).
- [Test 3 - Compact north-facing 25 x 40 ft](projects/test_3_compact_north/design.json) — [prompt](projects/test_3_compact_north/prompt.txt).
- [Test 4 - Selected bedroom window move](projects/test_4_bedroom_window_edit/design.json) — [prompt](projects/test_4_bedroom_window_edit/prompt.txt).

These are **local archives in this folder**, not projects inserted into the application's MongoDB dashboard.

## Generation method and assumptions

The supplied brief specified plot sizes and storeys but no full room lists. Complete prompts record the chosen programmes. Tests 1/2 face south (unspecified in brief). Test 3 uses the repository's existing compact two-storey north-facing test prompt. Its design is produced by the actual post-AI normalization/layout pipeline with an empty seed; no AI response is claimed.

Tests 1 and 2 use the production generate_home_design structured-prompt route, which bypasses Gemini. Test 3 uses the production post-AI normalization and compact layout solver with an empty seed, as the existing regression fixture does; it is not evidence of an AI response. Test 4 uses the production selection-scoped refinement dispatcher. No live Gemini requests were made.

The screenshots render the repository's real React floor-plan editor, JSON viewer and Three.js model viewer. A small evidence header supplies the test identity. The 3D capture uses local lights in place of the remote HDR environment to avoid an external image dependency. The diagnostic messages are the real client validator output. The before/after test deliberately adds one overlapping window: client diagnostics are 1 error before and 0 afterward.

Backend-valid does not imply a warning-free client view: the unmodified client also reports furnishing/minimum-size warnings for Tests 1 and 2. These have not been hidden in the captures. The compact validation example is free of other client issues.

A11 is a browser-rendered transcript of the actual terminal output, not a capture of a native PowerShell window. The raw logs and exact commands are supplied if a native terminal screenshot is required.

## Chapter 5 tables and logs

- [All individual timing runs](logs/timings.csv) and [timing summary](logs/timing_summary.csv).
- [Validation counts](logs/validation_counts.csv) and [case evidence](logs/validation_cases.json).
- [Device and renderer details, plus measured FPS](logs/browser_fps.json), [FPS table](logs/browser_fps.csv).
- [Run outcomes and disclosed preparation rejections](logs/run_outcomes.json).
- [Backend test output](logs/backend_tests.log), [frontend test output](logs/frontend_tests.log), and [test summary](logs/test_summary.json).

Existing suites: **212 backend tests passed; 30 frontend tests passed; no failures**.

Timing observations are measurements on the local development workstation, not controlled performance claims. Background work and cold/warm caches can affect the results. GLB load timing includes page startup, local transfer, Draco decode, model setup and the rendered-ready callback; it is not network download time alone.

AI response timing is **not measured / not applicable to the deterministic route**. The live authenticated end-to-end success rate is **not measured**; do not present the local 4/4 archived cases as that rate. Actual stage completion counts are recorded separately.

## Figure numbering

The requested filenames are retained as stable asset names. Final Chapter 5 caption numbers and later cross-references depend on the existing chapter's figure order, which is not included in this workspace. figure_index.csv supplies captions and marks final thesis numbers as pending. No thesis document or existing caption was modified.

## Reproduce

From the repository root:

```powershell
& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py designs
& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py tests
& backend/.venv/Scripts/python.exe -B images/_tools/generate_evidence.py blender
node images/_tools/capture.mjs plans
node images/_tools/capture.mjs models
& backend/.venv/Scripts/python.exe -B images/_tools/finalize.py
```

The browser capture needs installed frontend dependencies, Chrome or Edge, and permission to start browser/compiler subprocesses. Blender uses the installed Blender 5.1 executable. No application source files were changed.
