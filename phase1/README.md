# Phase 1: single-garment MVP (short-sleeve T-shirt)
Run: `../phase0/.venv/bin/python fit.py ../contracts/examples/fit_request.example.json --size all --out out`
View: `python3 -m http.server 8766 --directory ..` then open `http://localhost:8766/phase1/viewer/index.html`.
Per size it drafts a Teagan pattern for that size (`size_chart.json`), meshes and sews it, simulates on CPU (Newton Style3D) and writes `out/size_X/{fit_report.json,fitted/*.glb}`.
Reports are always `low` confidence until the fabric profile is calibrated and the body fit is within 1 cm.
Tests: `../phase0/.venv/bin/python -m pytest -q tests ../phase0/tests`

Default fabric is `woven_nonstretch_v1` (no stretch). A size is reported `does_not_fit` ("IMPOSSIBLE" in the viewer) if the flat pattern is smaller than the body, or if more than 1% of the cloth would have to stretch over 3% in a near-frictionless fit simulation. Sizes that pass get a second drape simulation with normal friction.
GPU: add `--device cuda:0`. Bodies: `sizes/my_request.json` (male) -> `out_male`, `sizes/female_request.json` -> `out_female`; the viewer switches between them.
