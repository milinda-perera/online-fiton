#!/usr/bin/env python3
"""Phase 1 CLI: body measurements -> fitted body -> size-specific T-shirt -> CPU cloth sim -> GLB + fit report.
usage: fit.py REQUEST.json --size S|M|L|XL|all [--fabric FILE] [--out DIR] [--frames 240]"""
import argparse, contextlib, io, json, os, runpy, shutil, subprocess, sys, pathlib, time, traceback
import jsonschema
if os.environ.get("VFP_DIE_WITH_PARENT"): import ctypes; ctypes.CDLL(None).prctl(1, 9)      # Linux: a simulation whose worker is gone would only waste time and write into the folder of the next one
ROOT = pathlib.Path(__file__).resolve().parents[1]; P0 = ROOT / "phase0"; P1 = ROOT / "phase1"
PY = str(P0 / ".venv/bin/python"); CLEARLY_BIGGER = 0.05   # if the flat garment exceeds the body by this much (m) everywhere, 'overstretched' means the cloth got caught, not that it is too small
MAX_STRETCHED_AREA = 0.01   # non-stretch: at most 1% of the cloth area may be stretched by more than 3%
PYN = str(P0 / ".venv-newton/bin/python")
ap = argparse.ArgumentParser(); ap.add_argument("request"); ap.add_argument("--size", default="all"); ap.add_argument("--fabric", default=str(P1 / "fabrics/woven_nonstretch_v2.json"))
ap.add_argument("--out", default=str(P1 / "out")); ap.add_argument("--frames", type=int, default=240); ap.add_argument("--device", default="cpu", help="cpu (product default) or cuda:0 (opt-in, development speed-up)"); ap.add_argument("--chart", default=str(P1 / "size_chart.json")); ap.add_argument("--patterns", help="folder with <size>/pattern/teagan_panels.json: use these instead of drafting"); ap.add_argument("--body-only", action="store_true", help="create the body in OUT/_body and stop"); ap.add_argument("--sleeve", choices=["short", "long"], default="short", help="stretch fabrics only"); ap.add_argument("--mesh", type=float, default=0.015, help="cloth triangle size in metres"); a = ap.parse_args(); a.fabric = str(pathlib.Path(a.fabric).resolve())
sch = lambda n: json.load(open(ROOT / f"contracts/json-schema/{n}.schema.json"))
req = json.load(open(a.request)); jsonschema.validate(req, sch("fit_request"))
fab = json.load(open(a.fabric)); jsonschema.validate(fab, sch("fabric_profile"))
chart = json.load(open(a.chart)); sizes = list(chart["sizes"]) if a.size == "all" else [a.size]
assert all(s in chart["sizes"] for s in sizes), f"unknown size; have {list(chart['sizes'])}"
stretchy = "max_stretch" in fab                        # stretch fabric: fitted cut, may be smaller than the body up to its stretch limit
if a.sleeve == "long" and not stretchy: sys.exit("long sleeves are only available for stretch fabrics")
out = pathlib.Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)
base = dict(os.environ, VFP_DEVICE=a.device)
if "particle_radius" in fab["solver_params"]["style3d"]: base["PRAD"] = str(fab["solver_params"]["style3d"]["particle_radius"])
if stretchy and fab.get("fit") != "relaxed" and req.get("gender", 0) > .5 and os.environ.get("VFP_SOFT") != "0": base["VFP_SOFT"] = "1"      # close-fitting cloth shapes the breasts: phase0/vfp/soft.py
if a.device == "cpu": base["CUDA_VISIBLE_DEVICES"] = ""   # prove the CPU path really runs without a GPU
def run(cmd, env, cwd=None):
    r = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True)
    if r.returncode: sys.exit(f"FAILED: {' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
def call(script, env, *argv):
    """Run one of our scripts of this same environment inside this process: loading trimesh and scipy again for each would take 2 s every time."""
    for k in ("common", "metrics"): sys.modules.pop(k, None)      # they read the folder from the environment when loaded
    keep, args, path = dict(os.environ), sys.argv, sys.path[:]; sys.argv = [str(script), *argv]
    try:
        os.environ.clear(); os.environ.update(env)
        with contextlib.redirect_stdout(io.StringIO()): runpy.run_path(str(script), run_name="__main__")
    except Exception: sys.exit(f"FAILED: {script}\n{traceback.format_exc()[-1500:]}")
    finally: os.environ.clear(); os.environ.update(keep); sys.argv, sys.path[:] = args, path
# ---- body (once)
import hashlib
key = hashlib.sha256((json.dumps(req, sort_keys=True) + "".join(open(P0 / f, "rb").read().hex() for f in ("vfp/anny_adapter.py", "vfp/measure.py", "vfp/fitcheck.py", "s1_body/run_s1_s3.py"))).encode()).hexdigest()
bdir = out / "_body"; t0 = time.time()
if not (bdir / "body/body_fitted.meta.json").exists() or not (bdir / "cache_key").exists() or (bdir / "cache_key").read_text() != key:
    shutil.rmtree(bdir, ignore_errors=True)
    env = dict(base, VFP_ARTIFACTS=str(bdir), VFP_TARGETS=json.dumps(req["measurements_m"]), VFP_GENDER=str(req.get("gender", 0.0)))
    run([PY, str(P0 / "s1_body/run_s1_s3.py")], env)
    (bdir / "cache_key").write_text(key)
body_s = time.time() - t0
if a.body_only: sys.exit(0)
reports = {}
for size in sizes:
    d = out / f"size_{size}"; shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True); shutil.copytree(bdir / "body", d / "body")
    env = dict(base, VFP_ARTIFACTS=str(d), VFP_SIZE_JSON=json.dumps(chart["sizes"][size]), VFP_FABRIC=a.fabric)
    t0 = time.time()
    if a.patterns: (d / "pattern").mkdir(); shutil.copy(pathlib.Path(a.patterns) / size / "pattern/teagan_panels.json", d / "pattern")
    elif stretchy: (d / "for_body.json").write_text(json.dumps(chart["sizes"][size])); run([PY, "-m", "vfp.fitted", str(d / "for_body.json"), a.sleeve, str(d)], env, cwd=str(P0))
    else: run(["node", "draft_tshirt.mjs"], env, cwd=str(P0 / "s4_pattern"))
    call(P0 / "s5_mesh/run_s5.py", env, str(a.mesh))
    gate = json.load(open(d / "garment/fit_check.json"))
    nonstretch = fab.get("stretch", True) is False
    need = gate.get("stretch_needed", {}) if stretchy else {}; worst = max(need, key=need.get) if need else None
    if worst and need[worst] > fab["max_stretch"]:
        bq = json.load(open(d / "body/body_fitted.meta.json"))["fit_quality"]
        rep = dict(schema_version="1.0", size=size, status="does_not_fit", confidence=dict(level="low", reasons=["the fabric's stretch limit is assumed, not measured"]), body=dict(status=bq["status"], max_abs_error_m=bq["max_abs_error_m"]),
            fabric=fab["name"], stretch_fabric=True, stretch_needed=need, garment_nominal_body_m=chart["sizes"][size], fit_check=gate, too_small=[], ease={},
            impossible_reason=f"{worst} needs {need[worst]*100:.0f}% stretch; this fabric stretches at most {fab['max_stretch']*100:.0f}%", limitations=["Not simulated: rejected by the pre-simulation stretch check."], artifacts={})
        jsonschema.validate(rep, sch("fit_report")); json.dump(rep, open(d / "fit_report.json", "w"), indent=1); reports[size] = rep; print(f"[{size}] IMPOSSIBLE  {rep['impossible_reason']}"); continue
    if nonstretch and not gate["fits"]:
        short = sorted(gate["too_small"], key=lambda x: -x["short_by_m"])
        rep = dict(schema_version="1.0", size=size, status="does_not_fit",
            confidence=dict(level="medium", reasons=["geometric check on the flat pattern: a non-stretch garment smaller than the body cannot be put on (tissue compression ignored)"]),
            body=dict(status=json.load(open(d / "body/body_fitted.meta.json"))["fit_quality"]["status"], max_abs_error_m=json.load(open(d / "body/body_fitted.meta.json"))["fit_quality"]["max_abs_error_m"]),
            fit_check=gate, too_small=[dict(where=x["where"], short_by_cm=round(x["short_by_m"] * 100, 1)) for x in short],
            ease={}, fabric=fab["name"], garment_nominal_body_m=chart["sizes"][size],
            limitations=["Not simulated: rejected by the pre-simulation fit check.", "Body tissue compression and garment construction ease allowances are not modelled."],
            artifacts=dict(fit_check=str(d / "garment/fit_check.json")))
        jsonschema.validate(rep, sch("fit_report")); json.dump(rep, open(d / "fit_report.json", "w"), indent=1); reports[size] = rep
        print(f"[{size}] IMPOSSIBLE  too small at: " + ", ".join(f"{x['where'].split(' (')[0]} by {x['short_by_m']*100:.1f} cm" for x in short)); continue
    sp = fab["solver_params"]["style3d"]; it = str(sp.get("iterations", 4)); two = "fit_stage" in sp; sim = [PYN, str(P0 / "s7_sim/run_newton.py"), "style3d"]; fit_st = None
    def stretched(m):
        if stretchy: return m.get("status") == "OK" and m["stretch"]["area_frac_over_limit"] > MAX_STRETCHED_AREA
        return nonstretch and m.get("status") == "OK" and m["stretch"]["area_frac_gt_3pct"] > MAX_STRETCHED_AREA
    if two:      # stage 1: near-frictionless, so snagging cannot look like a bad fit; this alone decides "impossible"
        nxt = subprocess.Popen(sim + [str(sp["frames"]), it, "sim"], env=dict(env, VFP_INIT="fit"), stdout=subprocess.DEVNULL, stderr=open(d / "sim.err", "w"))      # stage 2 gets ready now and starts by itself when stage 1 is done
        try: run(sim + [str(sp["fit_stage"]["frames"]), it, "fit"], dict(env, VFP_STAGE="fit")); call(P1 / "report_one.py", dict(env, VFP_SIM="fit"))
        except BaseException: nxt.kill(); raise
        m = json.load(open(d / "metrics.json")); fit_st = m.get("stretch"); impossible = stretched(m)
        if m.get("status") == "OK" and not impossible:   # stage 2: real friction, slack settles, gravity only at the end
            if nxt.wait(): sys.exit("FAILED: drape stage\n" + (d / "sim.err").read_text()[-1500:])
            call(P1 / "report_one.py", env)
        else: nxt.kill(); nxt.wait(); shutil.rmtree(d / "sim", ignore_errors=True); shutil.copytree(d / "fit", d / "sim")      # not needed: the garment cannot be worn
        (d / "sim.err").unlink()
    else:
        run(sim + [str(sp["frames"] if stretchy else a.frames), it, "sim"], env); call(P1 / "report_one.py", env); impossible = stretched(json.load(open(d / "metrics.json")))
    if impossible and ((gate["min_ease_m"] or 0) > CLEARLY_BIGGER or (need and need[worst] < 0.5 * fab["max_stretch"])):
        impossible = False; m = json.load(open(d / "metrics.json")); m["status"] = "FAILED (cloth got caught: it is overstretched although the garment is " + ("well within the fabric's stretch" if need else "larger than the body everywhere") + ")"
        json.dump(m, open(d / "metrics.json", "w"), indent=1)
    # GLB expects sim_style3d name
    shutil.copytree(d / "sim", d / "sim_style3d"); call(P0 / "s8_viewer/export_glb.py", env)
    m = json.load(open(d / "metrics.json")); bm = json.load(open(d / "body/body_fitted.meta.json"))
    why = []
    if m.get("status") != "OK": why.append("simulation failed or unstable")
    if fab["calibration"]["status"] != "calibrated": why.append("fabric profile is uncalibrated: stiffness/drape not validated against the real fabric")
    berr = bm["fit_quality"]["max_abs_error_m"]
    if berr > 0.01: why.append(f"body fit max error {berr*100:.1f} cm exceeds 1.0 cm tolerance")
    if m.get("status") == "OK" and m["penetration"]["max_depth_m"] > 0.005:
        where = [f"{n} {v['max_depth_m']*1000:.0f} mm" for n, v in m["penetration"]["by_panel"].items() if v["n_inside_gt_5mm"]]
        why.append("garment penetrates the body by more than 5 mm (" + ", ".join(where) + "); the solver cannot hold a garment this tight there, so the drape in that region is not reliable")
    if impossible:
        frac = m["stretch"]["area_frac_over_limit" if stretchy else "area_frac_gt_3pct"]; worst = [k for k, v in sorted(m["stretch"]["by_panel_area_frac_gt_3pct"].items(), key=lambda kv: -kv[1]) if v > MAX_STRETCHED_AREA]
        rep = dict(schema_version="1.0", size=size, status="does_not_fit", confidence=dict(level="low", reasons=["decided by simulation with an uncalibrated fabric profile"]),
            body=dict(status=bm["fit_quality"]["status"], max_abs_error_m=berr), fabric=fab["name"], garment_nominal_body_m=chart["sizes"][size], fit_check=gate, too_small=[], ease={},
            impossible_reason=f"{frac*100:.0f}% of the cloth would have to stretch by more than this fabric's {fab['max_stretch']*100:.0f}%" if stretchy else f"{frac*100:.0f}% of the cloth would have to stretch by more than 3% (mostly {', '.join(worst[:3])}); this fabric does not stretch", stretch_fabric=stretchy,
            simulation=dict(solver="newton-style3d", device=a.device, wall_s=m["wall_s"], frames=m["frames"], penetration=m.get("penetration"), stretch=m["stretch"]),
            limitations=["Decided by a near-frictionless simulation.", "Stretch limit (1% of area above 3%) is a platform rule, not calibrated on real garments."], artifacts=dict(metrics=str(d / "metrics.json")))
        jsonschema.validate(rep, sch("fit_report")); json.dump(rep, open(d / "fit_report.json", "w"), indent=1); reports[size] = rep
        print(f"[{size}] IMPOSSIBLE  {rep['impossible_reason']}"); continue
    status = "failed" if m.get("status") != "OK" else ("low_confidence" if why else "completed")
    rep = dict(schema_version="1.0", size=size, status=status, confidence=dict(level="low" if why else "medium", reasons=why),
        body=dict(status=bm["fit_quality"]["status"], max_abs_error_m=berr, errors_m=bm["fit_quality"]["errors_m"], measurements_m={k: v["value"] for k, v in bm["measurements"].items()}),
        simulation=dict(solver="newton-style3d", device=a.device, wall_s=m["wall_s"], peak_rss_mb=m["peak_rss_mb"], frames=m["frames"],
                        penetration=m.get("penetration"), edge_strain=m.get("edge_strain_ratio"), stretch=m.get("stretch"), fit_stage_stretch=fit_st, **({"soft_body": m["soft_body"]} if m.get("soft_body") else {})),
        ease=m.get("ease_circumference", {}), fabric=fab["name"], stretch_fabric=stretchy, stretch_needed=need, garment_nominal_body_m=chart["sizes"][size],
        limitations=["Ease is a geometric circumference difference, not a comfort or pressure estimate.", "No tight/loose verdict is given: thresholds need wear-test calibration.", "Single body model (Anny), single garment category."],
        fit_check=gate, artifacts=dict(glb=str(d / "fitted/fit_phase0.glb"), metrics=str(d / "metrics.json")))
    if not stretchy and nonstretch and gate["head_opening"]["ease_m"] < 0:
        rep["limitations"].append(f"Dressing: neck opening {gate['head_opening']['garment_m']*100:.0f} cm < head girth {gate['head_opening']['body_m']*100:.0f} cm; a non-stretch pullover needs a placket or slit to go over the head.")
    if status == "failed": rep["simulation"]["failure"] = m.get("status")
    jsonschema.validate(rep, sch("fit_report")); json.dump(rep, open(d / "fit_report.json", "w"), indent=1); reports[size] = rep
    if status == "failed":
        print(f"[{size}] FAILED  {m.get('status')}"); continue
    print(f"[{size}] {status}  wall {m['wall_s']:.0f}s  pen {m['penetration']['max_depth_m']*1000:.1f}mm  " + "  ".join(f"{k.split('_')[0]} ease " + (f"{v['ease_pct']:+.0f}%" if v['ease_pct'] is not None else "n/a") for k, v in rep['ease'].items()))
json.dump(dict(request=req, body_fit_s=body_s, fabric=fab["name"], sizes={s: dict(status=r["status"], ease=r["ease"], too_small=r.get("too_small"), impossible_reason=r.get("impossible_reason")) for s, r in reports.items()}), open(out / "summary.json", "w"), indent=1)
print("wrote", out)
