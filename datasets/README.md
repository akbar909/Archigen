# ArchiGen dataset implementation plan

**Goal** — Improve the choice between feasible floor plans and make furniture placement more realistic. ArchiGen will keep generating editable geometry from the user's brief. The first release uses reference matching and measured furniture spacing. It requires no model fine-tuning.

## What to put where

Paths are relative to the repository root. Keep the existing folder spelling on case-sensitive systems.

| Input | Location | Status on 26 December 2026 |
| --- | --- | --- |
| 3D-FRONT scenes | `datasets/raw/3D-FRONT/` | All 6,813 scenes scanned for furniture. |
| 3D-FUTURE categories | `datasets/raw/3d-future/model_info.json` | 16,563 unique records validated, including 1,751 without categories. |
| RPLAN | `datasets/raw/rplan/` | Access requested. Extract the original annotated PNGs here when available. Preserve channels, filenames and subdirectories. Keep the release label guide. |

**RPLAN and furniture work can proceed independently.** The initial spacing calculation reads scene positions and category metadata. Skip texture packs and furniture meshes for this step. If metadata is bundled in an archive, inspect its file list before downloading large model collections.

Record the source, release, acquisition date, applicable agreement and permitted uses for each input. Keep access forms and private agreements outside Git. Confirm permission for the intended research, derived statistics, hosted use and distribution separately. Keep any unconfirmed source out of production, including its derived index. The application can launch with its existing solver and approved assets.

## Rebuild furniture reports

Run `& backend/.venv/Scripts/python.exe -B backend/front_statistics.py` from the repository root. The metadata came from the [part 1 archive](https://huggingface.co/datasets/JIAQI-CHEN/3D-Front/tree/main), entry `3D-FUTURE-model-part1/model_info.json`. The scan caches furniture extracts by source hash under `.agent-cache/front-scenes/`. Git ignores this cache, raw inputs and processed results.

Under `datasets/processed/3d-front/`, see `summary.json` for validation and coverage, `scenes.json` for per-scene counts and hashes, `placements.json` for categories by room type, and `spacing.json` for nearest-pair distributions by room type. The anchors sofa, bed and dining table correspond to coffee table, nightstand and dining chair respectively. Distances are horizontal centres in metres. Only the sofa importer filters distances to 0.75–2.5 m. These whole-collection statistics include outliers and are for exploration only. They do not change live placement defaults.

`unmatched.json` lists absent and uncategorized IDs with an example scene. `missing_titles.json` counts placements of absent IDs by scene title label. Titles are diagnostic only. Placement counts exclude invalid furniture references, ambiguous IDs, malformed or nonfinite positions and coordinates beyond ±1,000 m. Unresolved child references lack both furniture and mesh declarations and are counted separately. The importer caches the metadata once per resolved path per build.

## What already works

- [Offline importer](../backend/reference_import.py) reads a local JSON manifest. It checks IDs, family membership and file hashes across splits. Its license field records the supplied label. A populated field alone cannot establish permission.
- [Design scoring](../backend/utils/design_quality.py) compares room aspect ratios and room-type adjacency against training floors. [Layout generation](../backend/utils/layout_engine_generation.py) ranks feasible alternatives. A single feasible candidate leaves no choice for ranking.
- [Furniture placement](../backend/utils/layout_engine_furniture.py) uses a sofa-to-coffee-table centre distance. The default is 1.25 m. The runtime bounds an imported median to 1.15–1.55 m.
- The [pilot manifest](../backend/tests/reference_pilot.json) uses local ArchiGen examples. The [import tests](../backend/tests/test_reference_import.py) exercise small fixtures. Neither establishes quality on the downloaded scenes or RPLAN.

The following phases describe planned work. Copying files into `raw/` does not start an import or change live designs.

## Phase 1 — Prepare the offline pipeline now

1. Keep originals read-only. Use the already ignored `.agent-cache/datasets/` for private manifests, intermediate records, rejected-file logs, indexes and evaluation reports. Keep reusable mapping definitions and synthetic tests in Git. Git excludes both datasets/raw/ and datasets/processed/.
2. Build a recursive inventory in sorted path order. Record relative paths, source release, stable IDs, SHA-256 hashes, byte counts and parse results. Process one scene at a time. Cache the model lookup once per release and checkpoint successful files so interrupted imports can resume.
3. Group duplicates and variants of the same dwelling before splitting. Respect supplied official splits where available. Otherwise use a fixed, documented family hash for a proposed 80/10/10 train, validation and test split. Keep related files together. Exclude unresolved duplicates from evaluation.
4. Validate a small sample first, then scale up. Record accepted, rejected and skipped counts with reasons. Fail the build for split leakage, missing mappings or empty training output. Keep the last verified index intact.

**Deliverable** — A reproducible inventory and a report accounting for every input file. Record the importer version, mapping hashes, metadata hash and split policy alongside each build.

## Phase 2 — Use the downloaded 3D-FRONT scenes

1. Check scene structure, room types, object references, finite positions, rotations and scales. Count unresolved references and invalid furniture. Some sampled titles are empty, so titles alone cannot identify furniture reliably.
2. Join each room child's `ref` to furniture `uid`, then furniture `jid` to the matching model record's `model_id`. Inspect actual metadata keys and category names before running the full collection. Adapt the importer if the release uses different keys. Report match rates by category and review unmatched IDs.
3. Verify axes and units on known examples. Start with the current nearest-sofa calculation within each room, using the horizontal X/Z plane. Report the distance distribution, sample count, rejected outliers and how often the runtime clamp changes the median. Inspect rooms with multiple seating groups for incorrect pairings.
4. Derive statistics from training scenes only. Compare the proposed spacing with the default on held-out scenes. Keep the default when the evidence is sparse or the result increases collisions, blocks doors or narrows circulation. Centre distance alone cannot establish the clearance between object edges.
5. Expand later to bed and nightstand placement, dining chairs, orientation relative to walls and compatible styles. Verify object bounds, orientation conventions and style labels before using them. Test with ArchiGen's actual asset dimensions.

**Deliverable** — A versioned spacing statistic with coverage and error reports. RPLAN is unnecessary for this phase.

## Phase 3 — When RPLAN arrives

1. Inventory PNGs recursively. Inspect representative masks and their channel histograms against the supplied release documentation. The current reader expects RGBA, green for category and blue for instance, with instance zero skipped. Verify these assumptions before assigning labels. Never convert masks to JPEG or flatten their channels.
2. Create a reviewed mapping from numeric labels to ArchiGen room types. Separate walls, openings, background and unknown labels from rooms. Check bedroom variants and repeated rooms visually. Quarantine unexplained encodings and record exclusions.
3. Run a small pilot across different room counts and shapes. Overlay extracted instances, boxes and inferred neighbours on the masks. Check for merged rooms, tiny fragments, repeated IDs and false links across walls. The current reader estimates adjacency from short pixel gaps. A neighbouring room does not prove a doorway exists.
4. Extract aspect ratios and adjacency signatures. Add normalized room area shares from instance pixels and retain room counts for filtering. Measure irregular rooms separately because bounding boxes can exaggerate their usable area. Only infer metres when a trustworthy scale is supplied.
5. After reviewing the pilot, process the full release in resumable batches. Compare counts and label distributions across splits. Keep validation and test signatures offline. Publish a compact training-only index for approved use.

**Deliverable** — A reviewed label map, a mask-quality report, split manifests and a searchable floor index. The first working RPLAN milestone is a verified match for a held-out floor with an explanation of which ratios and adjacencies influenced the score.

## Phase 4 — Connect references to generation

1. Parse the brief and retain explicit plot size, setbacks, floors, rooms, stair choices, frontage and access requirements. Generate multiple candidates where the solver supports alternatives. Reject invalid geometry before ranking.
2. Replace the current full scan at scale with buckets by room counts and types. Retrieve a short list for each floor, then compare aspect ratios, adjacency and validated area shares. Measure shortlist accuracy against the existing full scan. Keep the ordinary score when matches are weak or unavailable.
3. Tune the reference weight on validation cases. Record candidate count, match distance, selected candidate and fallback reason in private diagnostics. Verify that a closer reference cannot override explicit requirements. Keep stairs, vertical alignment and structural checks under the multi-floor solver.
4. Apply furniture statistics independently and rerun collision, opening and circulation checks. Verify the same positions in the 2D editor and Blender output. Never pair unrelated RPLAN and 3D-FRONT homes as ground truth.
5. Add independent switches for layout and furniture effects, plus safe fallback for missing, malformed or incompatible index files. Today a configured invalid path or version can raise an error. Test recovery before deploying.

## Phase 5 — Evaluate and release

Run the same briefs, provider responses, styles and seeds under four configurations. Compare the baseline, RPLAN alone, furniture statistics alone and both together. Use validation cases for tuning and reserve the test split for the final assessment.

| Check | Release decision |
| --- | --- |
| Geometry and intent | No new critical failures or lost explicit constraints. Include small plots, one to four floors, integrated and dedicated stairs, open frontage, gate only and walls returning to the house. |
| Layout quality | Compare room ratio error, expected adjacency, privacy conflicts and blind reviewer preferences. Report how many cases had multiple candidates and how often the chosen plan changed. |
| Furniture | Compare held-out spacing error, collisions, blocked openings and clear walking paths. Inspect representative furnished GLBs. |
| Runtime | Measure index size, startup memory and median and p95 generation time. Agree a latency budget before rollout. |
| Data isolation | Zero cross-split families or duplicate files. Verify every runtime record comes from an approved training source. |

Enable only improvements supported by the comparison. Stage a versioned index with a checksum on the backend, verify it before switching, and keep the previous version for rollback. The current loader reads a local path from `ARCHIGEN_REFERENCE_INDEX`. Leave it unset for the baseline. To roll back, restore the previous path or unset it and restart the API processes.

Keep raw datasets and private manifests out of the Blender S3 asset sync, frontend bundle and public CDN. If cloud deployment is permitted, deliver only the approved runtime index privately to the API. No raw dataset upload is needed for local evaluation.

## Commands available today

Run in a fresh PowerShell session at the repository root with the backend virtual environment installed. Pillow is needed for the PNG reader. The pilot uses only repository fixtures and leaves the reference setting scoped to the script block's cleanup.

```powershell
Push-Location backend
try {
    & .venv/Scripts/python.exe -B -m unittest discover -s tests -p test_reference_import.py -v
    if ($LASTEXITCODE) { throw "Reference tests failed" }
} finally { Pop-Location }

$work = New-Item -ItemType Directory -Force .agent-cache/datasets
$python = "backend/.venv/Scripts/python.exe"
$previousIndex = $env:ARCHIGEN_REFERENCE_INDEX
try {
    Remove-Item Env:ARCHIGEN_REFERENCE_INDEX -ErrorAction SilentlyContinue
    & $python -B backend/tests/run_design_benchmark.py --output "$work/baseline"
    if ($LASTEXITCODE) { throw "Baseline failed" }
    & $python -B backend/reference_import.py backend/tests/reference_pilot.json "$work/pilot.json"
    if ($LASTEXITCODE) { throw "Pilot import failed" }
    $env:ARCHIGEN_REFERENCE_INDEX = (Resolve-Path "$work/pilot.json").Path
    & $python -B backend/tests/run_design_benchmark.py --output "$work/pilot"
    if ($LASTEXITCODE) { throw "Pilot benchmark failed" }
} finally { $env:ARCHIGEN_REFERENCE_INDEX = $previousIndex }
```

Compare `baseline/report.json` and `pilot/report.json` under the work directory. The existing benchmark reports failures, warnings, matches and ranking opportunities. The additional metrics in Phase 5 still need implementation.

For real data, the existing importer accepts a JSON list. Every record requires `source`, unique `id`, `family`, `license`, `split` and `path`. Resolve file paths relative to the manifest. Use `rplan` with a verified inline `labels` object keyed by numeric strings, or `3d-front` with a `models` path to the matching metadata. Generate these records after validating the release.

## Later work

Add CubiCasa5K when drawing import is scheduled. The current SVG reader counts annotations. Image recognition and conversion to editable geometry remain separate tasks. Use Structured3D for reconstruction evaluation after adding geometry comparison beyond the existing matrix checks. Consider fine-tuning only after collecting reviewed prompt/design pairs and measuring which failures retrieval leaves unresolved. See the [existing reference workflow](../docs/frontage-and-design-quality.md) for approved pair export.
