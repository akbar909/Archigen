# Poly Haven imports for Archigen

Open [Review imports](./polyhaven-import.html) in a browser. This snapshot contains 38 model candidates and 351 surface materials. Thumbnails need internet access. Search for a category like `sofa`, `wall`, `floor`, `ground` or `plant`. Click the source link to inspect details and check the front view before you select anything. Save the selected IDs as `approved.json` in the repository root.

The source is [Poly Haven](https://polyhaven.com/our-api). Assets use CC0. Discovery uses an identifying User-Agent and the review page and editor credit Poly Haven. Keep those credits when integrating the API.

## Local workflow

Run these PowerShell examples from the project root. The importer uses Python 3.10+ with [its own dependencies](../blender/scripts/requirements-import.txt) and Blender for model conversion. Install missing dependencies with `& backend/.venv/Scripts/python.exe -m pip install -r blender/scripts/requirements-import.txt`. Blender 5.1 was tested. Set `--blender` to an executable path if automatic detection fails.

```powershell
$python = "backend/.venv/Scripts/python.exe"
$importer = "blender/scripts/import_polyhaven.py"
& $python $importer --approved approved.json
```

To refresh the candidate list, run one of these commands and open the generated HTML file. Discovery excludes IDs already in the local metadata directory.

```powershell
& $python $importer --discover --all
& $python $importer --discover --category sofa --limit 5 --review sofas.html
& $python $importer --discover --textures --category floor --review floors.html
```

Alternatively, approve specific IDs directly.

```powershell
& $python $importer --ids ph_sofa_02 ph_dark_wooden_planks_floor
```

- The importer maps approved IDs through its own allowlist. It checks file sizes and provider checksums, restricts external dependencies, imports static glTF into headless Blender, centers the base at floor level, measures dimensions in meters and exports a self-contained GLB. Large meshes undergo decimation. The default output limit is 50,000 triangles and 5 MB per bundle.
- Furniture uses 1K textures by default. Finishes use 2K when the three maps fit the budget, otherwise 1K. Explicit `--resolution 1k` or `--resolution 2k` overrides automatic resolution selection. Unsupported packages, excessive sizes and exact duplicates are rejected.
- Files follow the existing folders under `blender/assets/`. A finish consists of `ph_<id>_floor.jpg`, `ph_<id>_floor_normal.jpg` and `ph_<id>_floor_roughness.jpg`, with corresponding wall and ground suffixes. One JSON file in `blender/metadata/` records the paths, hashes, attribution and classification for each import.
- Existing IDs are verified and skipped. For a revised import use a new version, for example `--ids ph_sofa_02 --version 2 --yaw 180 --style vintage`. The new ID is `ph_sofa_02_v2`. The yaw correction is baked into the model. Review asymmetrical models visually. Tags and bounding boxes cannot reliably establish the intended front or style.
- A failed batch retains successful local imports and stops before any cloud writes. Address failed IDs or remove them from the approval file and rerun. A byte-identical duplicate under a different name is rejected.
- To test against the local library when S3 is configured, set `$env:ARCHIGEN_LOCAL_ASSETS = "1"` before starting the backend. Use a local Blender worker sharing that library. Unset the variable and restart the backend to resume S3 discovery.

## Publish approved assets

Deploy the updated backend, frontend and Blender worker together before using imports in production. Include `worker_server.py`, `scripts/polyhaven_sync.py`, `scripts/place_furniture.py` and `scripts/generate_house_materials.py` in the worker and restart it. The selective publisher never deploys runtime scripts.

Use your normal AWS configuration or `backend/api.env`. Check the printed bucket and keys during the dry run. The dry run still performs local imports and S3 reads.

```powershell
& $python $importer --approved approved.json --sync --dry-run
& $python $importer --approved approved.json --sync
```

To publish previously imported IDs without contacting Poly Haven, use `--publish ph_sofa_02 ph_dark_wooden_planks_floor`. Both commands accept `--bucket` and `--dry-run`. The publisher needs S3 read and put access to the selected keys and bucket listing permission for missing-object detection. It preflights conflicts, skips matching content, conditionally creates new objects and verifies each upload. The metadata record under `assets/metadata/` is written last for each asset. A retry resumes after partial failure. Existing objects with different content are protected. Keep the original files for saved designs.

## Runtime behavior

The authenticated `/assets/catalog` reads the S3 inventory and complete import records. It falls back to local files when there is no S3 inventory. The server and browser each cache the catalog for up to a minute. Refocus or reopen the editor after refresh. Thumbnails use Poly Haven previews. GLBs load on demand. The 2D palette shows floor furniture and the 3D editor supports additional mounting types. Materials appear once and load their sibling maps in Three.js and Blender.

New chat and wizard designs can replace eligible default slots with matching furniture by category, room, style and dimensions. The existing slot and clearance stay in place. A missing match leaves the original choice in place. Saved edits keep their chosen IDs. Select architectural finishes through the editor. Workers fetch the referenced import records and verified files as needed.

## Verification

```powershell
& $python -B backend/tests/test_polyhaven.py
& $python $importer --ids ph_sofa_02 ph_dark_wooden_planks_floor --root .agent-cache/polyhaven-check
& 'C:/Program Files/Blender Foundation/Blender 5.1/blender.exe' --background --factory-startup --python-exit-code 1 --python backend/tests/check_polyhaven_blender.py -- .agent-cache/polyhaven-check
```

Offline tests use an in-memory S3 substitute. The second command downloads real data into an isolated workspace. The Blender check places the sofa, applies the finish, exports a scene and verifies its embedded images and PBR maps.
