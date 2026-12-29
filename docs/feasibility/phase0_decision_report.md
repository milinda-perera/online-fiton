# Phase 0 decision report: CPU virtual fitting

**Decision: PROCEED, with Anny + FreeSewing (Teagan) + Newton Style3D, each behind an adapter.** Phase 0 exit criterion met: `phase0/run_phase0.sh` reproduces the CPU-only end-to-end demo in ~166 s (CUDA hidden). All numbers below come from `phase0/artifacts/phase0_sim_metrics.json` and the body meta file.

## Benchmark environment
i7-11800H (8C/16T), 7.5 GB RAM, Ubuntu 24.04 (kernel 7.0), Python 3.12.3, gcc 13.3, Node 22.23, torch 2.16 CPU, Warp 1.20.1, Newton 1.9.0.

## Results per step
1. **Anny**: installs, runs CPU-only (0.25 s/body after a one-off ~45 s model build cached in ~790 MB). Native frame is Z-up, front -Y; the adapter converts to Y-up, front +Z, metres. 13,718 verts / 27,420 tris, A-like rest pose. Code Apache-2.0, assets CC0. See licenses doc.
2-3. **Body + measurement**: own mesh-only measurement layer (stature, chest, waist, hip) agrees with Anny's height exactly; waist differs ~2.7 cm by definition. Fit (4 free phenotypes, gender fixed) cut errors from 3.7-14.9 cm to stature -0.75, chest +0.37, waist -1.73, hip +2.65 cm in 41 s. **Not within a 1 cm tolerance; status `needs_review`.** Needs more shape freedom/better landmarks.
4. **FreeSewing**: Teagan T-shirt drafts headless in Node with machine-readable panels (front/back half-panels on fold, sleeve). Seam pairs are NOT provided, so I derived them from named points. Garment inputs beyond chest/waist/hips were proportional placeholders.
5. **Panel->mesh**: platform-owned converter: 1,271 verts / 2,286 tris at 2.5 cm, min angle 27°, no missing boundary edges, explicit seam pairs.
6. **Solver evaluation** (same garment/body/CPU), 300 frames at 60 fps x 10 substeps:

| Solver | Result |
|---|---|
| Newton **Style3D** (projective dynamics, panel rest shapes) | 54 s, 344 MB, 0 vertices inside body (min clearance 2.6 mm), edge strain max 1.10, bitwise repeatable across two runs. **Selected.** |
| Newton VBD | 90 s, 35 vertices inside body (max 4.6 cm), still moving at 0.5 m/s. Fails the gate with default tuning. |
| Newton XPBD | Unstable (speeds >700 m/s), insensitive to stiffness; grid sanity test did not explode. Root cause not isolated; inconclusive, not rejected on merit. |
| MuJoCo flex, PyBullet, Taichi | Not run (no seam/concave-body fit or not a cloth solver). |

7. **T-shirt on body**: draped, stable, ease about 22% at chest, 41% at waist, 33% at hem (matches pattern width, as expected for this box-cut tee).
8. **GLB + Three.js**: 0.54 MB GLB (metadata in glTF extras), loads in headless Chrome, 14,909 verts, 1.136 x 1.743 x 0.537 m.
9. **Limitations** (below). 10. This report.

## Limitations and risks
- Fabric parameters are uncalibrated placeholders; no pressure/tension or fit claims are supported. Ease is geometric only.
- Body-measurement fit misses 1 cm tolerance; only torso circumferences and stature are measured.
- Seam definitions are hand-derived for one garment; FreeSewing 4.10.2 has undeclared dependencies; pin versions.
- Garment is faceted (2.5 cm), no self-collision, no render-mesh mapping, no texture/UV. Welded-seam approach needs reasonable initial placement (initial stretch up to 4x was needed to stay stable; a 24x bug broke solvers).
- Newton Style3D carries an "experimental" caveat for some solvers and a young API; wrap it behind the solver interface.
- Only one body, one garment, one size; solver tests used one tuning each.

## Next (Phase 1 entry)
Define the JSON schemas from the current examples, fix hip/waist fitting, add more shape parameters, calibrate one fabric, add a smoothed render mesh, and test 2-3 bodies/sizes.

## Update (Phase 1): body-fit accuracy fixed
- Cause: only 4 global phenotypes were free, and hard min/max slice measurements made the objective noisy, so the optimiser stalled.
- Fix: a 2-stage fit (phenotypes, then Anny's `measure-bust/waist/hips-circ-incr` local controls plus height, lightly regularised) and soft-extremum measurements.
- Result: 6 test bodies (1.55-1.95 m, both genders, lean to heavy) all within 0.15 cm on stature, chest, waist and hip. Fit time 26-58 s. Locals stayed within ±0.6. Regression test in `phase0/tests`.
- Also found: stiffer, more damped Style3D contact (ke 1e2, kd 1e-2) is now the default, after the size S shirt flew off with the old values. The metrics now fail escaped or non-converged garments, which previously could exhaust RAM.
