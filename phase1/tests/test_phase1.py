import json, pathlib, jsonschema
R = pathlib.Path(__file__).resolve().parents[2]; O = R / "phase1/out"
sch = lambda n: json.load(open(R / f"contracts/json-schema/{n}.schema.json"))
rep = lambda s: json.load(open(O / f"size_{s}/fit_report.json"))
def test_example_request_and_fabric_valid():
    jsonschema.validate(json.load(open(R / "contracts/examples/fit_request.example.json")), sch("fit_request"))
    jsonschema.validate(json.load(open(R / "phase1/fabrics/cotton_jersey_v0.json")), sch("fabric_profile"))
def test_reports_valid_and_honest():
    for s in ("S", "M", "L", "XL"):
        r = rep(s); jsonschema.validate(r, sch("fit_report"))
        assert r["confidence"]["level"] == "low"      # uncalibrated fabric must never read as high confidence
        assert not any("body fit" in x for x in r["confidence"]["reasons"]), "body fit should now be within 1 cm"
        if r["status"] != "failed" and r["simulation"]["penetration"]["max_depth_m"] > 0.005:
            assert any("penetrates" in x for x in r["confidence"]["reasons"])   # a deep penetration must be reported
def test_sizes_M_up_have_no_penetration():
    for s in ("M", "L", "XL"):
        assert rep(s)["simulation"]["penetration"]["max_depth_m"] < 0.005
def test_ease_increases_with_size():
    for part in ("chest", "waist"):
        c = [next(v["ease_pct"] for k, v in rep(s)["ease"].items() if k.startswith(part)) for s in ("S", "M", "L", "XL")]
        assert c == sorted(c), (part, c)

# ---- non-stretch fabric (woven_nonstretch_v0)
def test_nonstretch_rejects_too_small_sizes_without_simulating():
    for s in ("S", "M", "L", "XL"):   # 1.95 m / 122 cm chest body: larger than every size in the chart
        r = json.load(open(R / f"phase1/out_large_woven/size_{s}/fit_report.json")); jsonschema.validate(r, sch("fit_report"))
        assert r["status"] == "does_not_fit" and r["too_small"] and all(t["short_by_cm"] > 0 for t in r["too_small"])
        assert not (R / f"phase1/out_large_woven/size_{s}/sim").exists()          # rejected before simulation
def test_nonstretch_fitting_sizes_simulate_cleanly():
    for s in ("S", "M", "L", "XL"):
        r = json.load(open(R / f"phase1/out_me_woven/size_{s}/fit_report.json")); jsonschema.validate(r, sch("fit_report"))
        assert r["fit_check"]["fits"] and r["status"] == "low_confidence"
        assert r["simulation"]["penetration"]["max_depth_m"] < 0.005
        assert r["simulation"]["edge_strain"]["p95"] < 1.05                       # non-stretch: <5% stretch on 95% of edges

# ---- default non-stretch pipeline: male + female, "impossible" verdicts, fine mesh
import subprocess, sys, pytest
sys.path.insert(0, str(R / "phase0"))
@pytest.mark.parametrize("who", ["male", "female"])
def test_wearable_sizes_do_not_stretch(who):
    st = {s: json.load(open(R / f"phase1/out_{who}/size_{s}/fit_report.json")) for s in ("S", "M", "L", "XL")}
    for r in st.values():
        jsonschema.validate(r, sch("fit_report")); assert r["fabric"] == "woven_nonstretch_v2" and r["body"]["max_abs_error_m"] < 0.01
        if r["status"] == "does_not_fit": assert r["too_small"] or r["impossible_reason"]
        else: assert r["status"] == "low_confidence" and r["simulation"]["fit_stage_stretch"]["area_frac_gt_3pct"] <= 0.01 and r["simulation"]["stretch"]["area_frac_gt_3pct"] <= 0.03 and r["simulation"]["penetration"]["max_depth_m"] < 0.005
    assert st["S"]["status"] == "does_not_fit" and st["M"]["status"] == "low_confidence"   # S: arms too tight; M: must not be a false "impossible"
@pytest.mark.parametrize("size", ["S", "M", "L", "XL"])
@pytest.mark.parametrize("h", [0.025, 0.015])
def test_no_zero_area_triangles(size, h):
    from vfp import panels as PN
    T = PN.build_tshirt(R / f"phase1/out_male/size_{size}/pattern/teagan_panels.json", h=h)
    assert not any(T["meta"]["missing_boundary_edges"].values())
    assert all(PN.triangle_quality(T[k][0], T[k][2])["degenerate"] == 0 for k in ("front", "back", "sleeve"))
def test_fabric_hangs_down_under_gravity():   # v1 failed this (8%): cloth floated below the bust
    import subprocess
    o = subprocess.run([str(R / "phase0/.venv-newton/bin/python"), str(R / "phase1/tests/hang_check.py"), str(R / "phase1/fabrics/woven_nonstretch_v2.json")], capture_output=True, text=True)
    assert o.returncode == 0, o.stderr[-800:]
    assert float(o.stdout.split("DROP")[1]) > 0.7
@pytest.mark.parametrize("who", ["male", "female"])
def test_long_hem_starts_around_both_legs(who):   # it used to start between them, get caught, and give a false "impossible"
    import numpy as np, trimesh
    from vfp import assemble as AS, measure as M
    b = np.load(R / f"phase1/out_{who}/_body/body/body_fitted.npz"); body = trimesh.Trimesh(b["vertices"], b["faces"], process=False)
    ys = [y for y in np.arange(0.62, 0.90, 0.02) if M.torso_loop(body, y) is None]; assert ys
    phis, tab, cen = AS._radial_table(body, np.array(ys))
    for k, y in enumerate(ys):
        v = b["vertices"]; v = v[(np.abs(v[:, 1] - y) < 0.01) & (np.abs(v[:, 0]) < 0.25)]; d = np.c_[np.sin(phis), np.cos(phis)]
        q = v[:, [0, 2]] - cen[k]; support = ((cen[k] + tab[k][:, None] * d - cen[k]) @ d.T).max(0)      # start loop reaches at least as far as the legs, in every direction
        assert (support >= (q @ d.T).max(0) - 0.012).all(), y
def test_print_uvs_are_panel_metres_the_right_way_round():
    import numpy as np, trimesh
    d = R / "phase1/out_female/size_M"; sc = trimesh.load(d / "fitted/fit_phase0.glb"); P = json.load(open(d / "pattern/teagan_panels.json"))["panels"]
    assert {"body", "garment_front", "garment_back", "garment_sleeve_L", "garment_sleeve_R"} <= set(sc.geometry)
    for k in ("front", "back"):
        g = sc.geometry["garment_" + k]; x, y = g.visual.uv[:, 0] - 0.5, 1 - g.visual.uv[:, 1]; o = np.array(P[k]["outline_m"])      # trimesh flips v back on load
        assert abs(x.max() - o[:, 0].max()) < 2e-3 and abs(x.min() + o[:, 0].max()) < 2e-3 and abs(y.max() - o[:, 1].max()) < 2e-3
        mid = (np.abs(x) > 0.05); assert (np.sign(x[mid]) == np.sign(g.vertices[mid, 0])).mean() > 0.99      # +x is the wearer's left on both panels
        assert np.corrcoef(y, g.vertices[:, 1])[0, 1] < -0.95                                                # y runs down
        e = g.edges_unique; r3 = np.linalg.norm(g.vertices[e[:, 0]] - g.vertices[e[:, 1]], axis=1); r2 = np.hypot(*(np.c_[x, y][e[:, 0]] - np.c_[x, y][e[:, 1]]).T)
        assert 0.97 < np.median(r3 / r2) < 1.03                                                              # so a print keeps its real size
def stretch_reports(who): return {k: json.load(open(R / f"phase1/out_stretch_{who}/size_{k}/fit_report.json")) for k in ("S", "M", "L", "XL")}
@pytest.mark.parametrize("who", ["male", "female"])
def test_stretch_sizes(who):
    for k, r in stretch_reports(who).items():
        jsonschema.validate(r, sch("fit_report")); assert r["stretch_fabric"] and r["status"] in ("low_confidence", "does_not_fit"), (k, r["status"])
        if r["status"] == "low_confidence": s = r["simulation"]; assert s["penetration"]["max_depth_m"] < 2e-3 and s["stretch"]["area_frac_over_limit"] <= 0.01 and max(r["stretch_needed"].values()) <= s["stretch"]["limit"], k
    assert any(max(r["stretch_needed"].values()) > 0.05 for r in stretch_reports(who).values())        # really worn stretched, not just a loose shirt
    assert json.load(open(R / "phase1/fabrics/woven_nonstretch_v2.json"))["stretch"] is False          # the no-stretch fabric stays no-stretch
def test_stretch_top_too_small_is_impossible(tmp_path):       # rejected before simulating
    c = tmp_path / "chart.json"; c.write_text(json.dumps(dict(sizes=dict(kid=dict(stature=1.25, chest_circumference=.60, waist_circumference=.52, hip_circumference=.60))))); import shutil; shutil.copytree(R / "phase1/out_male/_body", tmp_path / "o/_body")
    o = subprocess.run([str(R / "phase0/.venv/bin/python"), str(R / "phase1/fit.py"), str(R / "phase1/sizes/my_request.json"), "--size", "kid", "--chart", str(c), "--fabric", str(R / "phase1/fabrics/stretch_knit_v0.json"), "--out", str(tmp_path / "o")], capture_output=True, text=True)
    r = json.load(open(tmp_path / "o/size_kid/fit_report.json")); assert r["status"] == "does_not_fit" and "stretches at most 50%" in r["impossible_reason"], o.stdout
