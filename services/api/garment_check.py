"""Asset validation for one size (runs in phase0/.venv). usage: garment_check.py PANELS.json OUTDIR -> OUTDIR/report.json + mesh.npz
Untrusted pattern files end up here, so any geometry problem is reported as an error of the garment, not a crash."""
import json, math, pathlib, sys
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "phase0"))
from vfp import contracts as C, fitcheck as FC, panels as PN
def strappy(D):
    """A strap top is always drafted here, never uploaded: its outline is rebuilt from the measurements, so what is checked is what is sewn."""
    from vfp import strappy as ST
    R = ST.build(D, .015); P = R["panels"]; err = []; L = lambda n, i: FC._edge_len(P[n][1][i])
    if R["missing"]: err.append("some panel edges could not be meshed")
    if any(PN.triangle_quality(p[1], p[2])["degenerate"] for p in P.values()): err.append("mesh has zero-area triangles")
    for s in R["seams"]:
        a, b = ((q[0][0], [x[1] for x in q]) for q in zip(*s["pairs"])); x, y = L(*a), L(*b)
        if not s["name"].startswith("strap") and abs(x - y) / max(x, y) > .30: err.append(f"{s['name'].replace('_', ' ')} seam: lengths differ by {abs(x - y) / max(x, y) * 100:.0f}%")
    f = D["finished_m"]; cm = {k: round(v * 100, 1) for k, v in f.items()} | dict(armhole_depth=round(R["shape"]["A"] * 100, 1))
    np.savez_compressed(out / "mesh.npz", **{f"{k}_{n}": p[i] for k, p in P.items() for n, i in (("vertices", 1), ("triangles", 2))})
    return err, cm, dict(triangles=int(sum(len(p[2]) for p in P.values())), sha256=C.sha256(out / "mesh.npz"))
pf, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]); err, warn, cm, mesh = [], [], None, None
# plausible finished-garment sizes (cm) for an adult T-shirt
LIMITS = dict(chest=(60, 220), hem=(55, 300), length=(35, 135), sleeve_opening=(18, 90), neck_opening=(35, 120))
def finite(ps): return all(len(q) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) and abs(v) < 3 for v in q) for q in ps)
cut_tol = .12
try:
    D = json.load(open(pf)); P = D["panels"]
    if D.get("cut") == "strappy" and D.get("source", {}).get("name") == "vfp/strappy": err, cm, mesh = strappy(D); raise StopIteration
    if D.get("cut") == "fitted": LIMITS.update(chest=(45, 200), hem=(45, 300), sleeve_opening=(12, 90)); cut_tol = .30      # stretch cut: smaller than the body, and the cloth evens out the cap seam
    for k in ("front", "back", "sleeve"):
        if not 8 <= len(P[k]["outline_m"]) <= 20000 or not finite(P[k]["outline_m"]) or not finite(P[k]["points"].values()): raise ValueError(f"{k} panel has missing or out-of-range points")
    R = PN.build_tshirt(pf, h=0.015); E = R["edges"]; L = FC._edge_len
    if any(R["meta"]["missing_boundary_edges"].values()): err.append("some panel edges could not be meshed")
    if any(PN.triangle_quality(R[k][0], R[k][2])["degenerate"] for k in ("front", "back", "sleeve")): err.append("mesh has zero-area triangles")
    f, b, sl = P["front"]["points"], P["back"]["points"], P["sleeve"]["points"]
    row = lambda p, y: FC._half_width(np.array(p["outline_m"]), y)
    cm = dict(chest=2 * (row(P["front"], f["armhole"][1] + .01) + row(P["back"], b["armhole"][1] + .01)), hem=2 * (row(P["front"], f["hem"][1] - .01) + row(P["back"], b["hem"][1] - .01)),
              length=f["hem"][1] - f["hps"][1], sleeve_opening=sl["hemRight"][0] - sl["hemLeft"][0], neck_opening=2 * (L(E["front"]["neck"]) + L(E["back"]["neck"])), sleeve_length=sl["hemRight"][1] - min(q[1] for q in P["sleeve"]["outline_m"]), upper_sleeve=sl["bicepsRight"][0] - sl["bicepsLeft"][0], shoulder_width=2 * f["shoulder"][0], armhole_depth=f["armhole"][1] - f["hps"][1], neck_width=2 * f["neck"][0], neck_depth=f["cfNeck"][1] - f["hps"][1] if "cfNeck" in f else float("nan"))
    cm = {k: round(float(v) * 100, 1) for k, v in cm.items() if math.isfinite(v)}
    if D.get("source", {}).get("name") == "vfp/tailor": cm |= {k: round(D["finished_m"][k] * 100, 1) for k in D["finished_m"]}      # drafted here: the exact measurements
    for k, v in (D.get("asked_finished_m") or {}).items():      # the drafting could not reach a finished size the shop asked for
        got = D["finished_m"][k]
        if abs(got - v) > .01: err.append(f"{k.replace('_', ' ')} of {v*100:.1f} cm is not possible (closest: {got*100:.1f} cm)")
    for k, (lo, hi) in LIMITS.items():
        if not lo <= cm[k] <= hi: err.append(f"{k.replace('_', ' ')} is {cm[k]} cm, expected {lo}-{hi} cm (wrong units?)")
    # edges that are sewn together must be about the same length
    for name, x, y, tol in (("side seam", E["front"]["side"], E["back"]["side"], .03), ("shoulder seam", E["front"]["shoulder"], E["back"]["shoulder"], .03),
                            ("front armhole and sleeve cap", E["front"]["armhole"], E["capFront"], cut_tol), ("back armhole and sleeve cap", E["back"]["armhole"], E["capBack"], cut_tol)):
        d = abs(L(x) - L(y)) / max(L(x), L(y))
        if d > tol: err.append(f"{name}: lengths differ by {d*100:.0f}%")
    if cm["neck_opening"] < (56 / 1.3 if D.get("cut") == "fitted" else 56):      # a stretch neckline opens by about 30%
        warn.append(f"neck opening {cm['neck_opening']} cm may not pass over an adult head without a placket")
    np.savez_compressed(out / "mesh.npz", **{f"{k}_{n}": R[k][i] for k in ("front", "back", "sleeve") for n, i in (("vertices", 0), ("triangles", 2))})
    mesh = dict(triangles=int(sum(len(R[k][2]) for k in ("front", "back", "sleeve"))), sha256=C.sha256(out / "mesh.npz"))
except StopIteration: pass
except Exception as e: err.append("these sizes cannot be cut together: the outline of a piece crosses itself. Check the measurements for a typing mistake" if "invalid polygon" in str(e) else f"pattern geometry is not a usable T-shirt ({type(e).__name__}: {str(e)[:120]})")
C.write_json(out / "report.json", dict(schema_version="1.0", ok=not err, errors=err, warnings=warn, garment_cm=cm, mesh=mesh, units="cm for garment_cm, metres in mesh.npz", pattern_sha256=C.sha256(pf), checked_at=C.now()))
