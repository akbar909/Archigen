# Measured local results

These are local stage measurements, not an authenticated live end-to-end evaluation.

| Stage / input | Runs | Observed seconds | Mean seconds |
|---|---:|---|---:|
| layout_processing / test_1_single_storey | 3 | 0.079, 0.041, 0.041 | 0.054 |
| layout_processing / test_2_two_storey | 3 | 0.077, 0.075, 0.075 | 0.076 |
| layout_processing / test_3_compact_north | 3 | 0.025, 0.024, 0.023 | 0.024 |
| blender_generation / test_2_two_storey | 3 | 109.993, 109.677, 210.886 | 143.518 |
| glb_load / test_2_two_storey | 3 | 14.045, 6.792, 6.700 | 9.179 |
| AI response | 0 | Not measured: deterministic routes / post-AI seed | N/A |

GLB load includes page startup, local transfer, Draco decode and model setup. Load run 3 is retained to 0.01 s from the runner's console after a later comparison-view selector failed; see the raw timing notes. Blender measurements were taken during development activity, which may explain variability.

| Validation probe category | Observed count | Probes |
|---|---:|---:|
| valid_accepted | 3 | 3 |
| repairable_corrected | 1 | 1 |
| unrepairable_rejected | 1 | 1 |
| user_placements_preserved | 1 | 1 |

These counts cover three generated plans and three controlled probes. They are not an estimate over a wider population. The deliberate window-overlap example has 1 client error before repair and 0 after repair.

Device: **Intel(R) Core(TM) i7-10850H CPU @ 2.70GHz**, 16 GiB RAM, 12 logical cores, Windows 10.0.22622.

Browser: **Chrome/157.0.8103.51**. Renderer: **ANGLE (Intel, Intel(R) UHD Graphics (0x00009BC4) Direct3D11 vs_5_0 ps_5_0, D3D11)**. WebGL canvas: 1666 x 946.

| Sample | Frames | Duration (s) | FPS |
|---|---:|---:|---:|
| 1 | 62 | 4.998 | 12.40 |
| 2 | 65 | 5.014 | 12.96 |
| 3 | 66 | 4.988 | 13.23 |

Conditions: stationary dollhouse view, both storeys and roof visible, full furnished 58 MB Blender GLB, headless Chrome. These FPS samples describe that exact view and machine; the final cutaway screenshot uses the same model with the upper floor and roof hidden.

Existing test suites: **212 backend + 30 frontend = 242 passed**, with no failures or skipped tests.

Local archive completion: **4/4 final documented cases**. Stage repeats: **9/9 layouts**, **3/3 Blender exports**, **3/3 model loads**. Three preliminary rejections are separately disclosed in run_outcomes.json. These denominators apply to final documented inputs only.

**Live authenticated end-to-end completed/attempted rate: not measured. AI response time: not measured.** Do not substitute the local archive completion count for the live application rate.
