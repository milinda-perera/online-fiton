#!/usr/bin/env bash
# Phase 0 end-to-end CPU-only demo.  Usage: ./run_phase0.sh [ALL=1 to also re-run VBD/XPBD candidates]
# Requires: .venv (body/measure/mesh), .venv-newton (solver), s4_pattern/node_modules, s8_viewer/node_modules.
set -euo pipefail
cd "$(dirname "$0")"
export CUDA_VISIBLE_DEVICES=""            # prove CPU-only
t0=$(date +%s)
step() { echo; echo "=== $1"; }
step "1-3 body (Anny) + independent measurements + fitting"; .venv/bin/python s1_body/run_s1_s3.py | grep -E "^(params|stature|chest|waist|hip|wrote)"
step "4 pattern (FreeSewing Teagan)";                      (cd s4_pattern && node draft_tshirt.mjs)
step "5 panel->mesh + seams + initial placement";          .venv/bin/python s5_mesh/run_s5.py | grep -E "verts|initial"
step "7 simulation: Newton Style3D x2 (repeatability)";    .venv-newton/bin/python s7_sim/run_newton.py style3d 300 4 sim_style3d | grep done
                                                           .venv-newton/bin/python s7_sim/run_newton.py style3d 300 4 sim_style3d_repeat | grep done
if [ "${ALL:-0}" = "1" ]; then
  step "6 candidate solvers (VBD, XPBD)"
  .venv-newton/bin/python s7_sim/run_newton.py vbd 300 10 sim_vbd | grep done
  EKE=1e-3 .venv-newton/bin/python s7_sim/run_newton.py xpbd 100 10 sim_xpbd | grep done
fi
step "metrics";                                            .venv/bin/python s7_sim/metrics.py > /dev/null && echo "artifacts/phase0_sim_metrics.json"
step "8 GLB export";                                       .venv/bin/python s8_viewer/export_glb.py
step "tests";                                              .venv/bin/python -m pytest -q tests | tail -2
echo; echo "Phase 0 demo finished in $(( $(date +%s) - t0 )) s"
