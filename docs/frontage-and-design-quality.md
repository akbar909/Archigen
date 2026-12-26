# Frontage and design quality

New houses start with an open frontage. In the wizard, use **Extra Features → Entrance & boundary walls**. In the ground-floor editor, clear the selection and open **Properties**. Choose a preset, then change any side, gate position, connection, height or finish. Left and right are relative to a person on the road facing the house. Save the draft and rebuild the model after changing a site.

For a short courtyard, choose **Front courtyard**. For a gate within the existing building, choose **House entrance gate**. It uses the street-facing garage opening when available, otherwise the main doorway. This replaces that opening's model. A street gate has its own posts. A selected front wall always leaves access even when there is no gate.

Try “No boundary walls, just a main gate”, “Left and right boundary walls with a gate”, “Gate integrated into the house” or “Remove the boundary wall”. An explicit special requirement can override the wizard selection. Check the resolved site plan when giving mixed instructions.

The saved preference is `exterior.frontage`. Preflight derives plot-relative rectangles in metres, the gate opening, its posts, the entrance path and driveway. Old snapshots without this field retain their previous rendering until edited. An off-road garage produces a review warning. The solver does not simulate vehicle swept paths, certify local bylaws or verify structural loads.

## Local release checks

Run from the repository root in PowerShell with the existing backend environment and frontend dependencies.

```powershell
& backend/.venv/Scripts/python.exe -B -m unittest discover -s backend/tests
& backend/.venv/Scripts/python.exe -B backend/tests/run_design_benchmark.py --output .agent-cache/launch-benchmark
& backend/.venv/Scripts/python.exe -B backend/tests/run_blender_integration.py --blender "C:/Program Files/Blender Foundation/Blender 5.1/blender.exe" --frontages
Set-Location frontend
node --test tests/*.test.mjs
node tests/run-mobile-browser.mjs --frontage
npm.cmd run build
```

The benchmark checks eight frontage arrangements on all four road edges and seven residential briefs. Each output contains the requirements, the generated design and a pending review flag. The report records warnings, generation time, reference matches, furniture count and ranking metrics. The simple street cases isolate perimeter geometry. They do not establish how well complex houses generalize. The GLB check independently counts exported gates, posts and wall nodes for three designs. The browser harness uses local Python geometry and a test transport.

Release the frontend and API together with both Blender scripts, `generate_house_openings.py` and `generate_house_vertical.py`. An older worker can still create four walls or add a second gate. For an S3-backed worker follow the focused script sync procedure in the Blender README. Smoke-test a new project and an older saved version on the target worker.

## Local data pilot

Use this workflow from the repository root. The test manifest contains project examples. It does not authorize redistribution of assets or production training. The optional reference index is disabled when the environment variable is absent.

```powershell
New-Item -ItemType Directory -Force .agent-cache
& backend/.venv/Scripts/python.exe -B backend/reference_import.py backend/tests/reference_pilot.json .agent-cache/reference-pilot.json
$env:ARCHIGEN_REFERENCE_INDEX = (Resolve-Path .agent-cache/reference-pilot.json).Path
& backend/.venv/Scripts/python.exe -B backend/tests/run_design_benchmark.py --output .agent-cache/reference-benchmark
Remove-Item Env:ARCHIGEN_REFERENCE_INDEX
```

Use a JSON list with one entry per source. Supply a unique `id`, `source`, `path` relative to the manifest, `family` shared by all variants, `license` identifying applicable terms and a `split` of `train`, `validation` or `test`. Family and file digest checks reject cross-split duplication. Only training records affect reference ranking and sofa spacing. The importer processes local files and does not download datasets.

| Source | Inputs and use |
| --- | --- |
| archigen | Canonical design JSON. Preflight checks geometry before indexing aspect ratios and shared walls. |
| rplan | Four-channel PNG and a release-specific `labels` object mapping green-channel values to ArchiGen room types. The blue channel identifies instances. Install Pillow in the offline import environment. Short gaps estimate adjacency. No real-world dimensions are inferred. |
| 3d-front | Scene JSON plus `models` pointing to the matching 3D-FUTURE model_info.json. Training pairs give a median sofa to coffee table centre distance, bounded to 1.15–1.55 m. |
| cubicasa | SVG annotation inventory for spaces, walls, doors and windows. |
| structured3d | annotation_3d.json inventory and basic incidence matrix checks. |

An optional `--pairs output.jsonl` exports ArchiGen records marked `"review": "approved"` with a reviewer and prompt. Attach corrections and an artifacts object mapping names such as plan, GLB, interior or exterior to local files. Paths and hashes are recorded. Source review and license fields are supplied by the curator. Keep the split labels when creating any future fine-tuning set. A pending benchmark record is not an approved example.
