"""Fitted cut for stretch fabrics: a T-shirt drafted smaller than the body, with short or long sleeves. Pattern files made here carry cut="fitted".
Proportions come from phase1/experiments/stretch_top (tuned on one body, uncalibrated)."""
import json, os, pathlib, subprocess, sys
import numpy as np, trimesh
from . import assemble as AS, contracts as C, fitcheck as FC
S4 = pathlib.Path(__file__).resolve().parents[1] / "s4_pattern"
CAP_HEIGHT = 0.6                                       # knit tops have a flatter sleeve cap than the loose Teagan shirt

def draft(body_m, sleeve, out):
    """body_m: the body (metres) this size is made for. Writes out/pattern/teagan_panels.json."""
    out = pathlib.Path(out); H = body_m["stature"]; k = H / 1.65; mm = lambda v: int(round(v * 1000))
    m = dict(chest=mm(.844 * body_m["chest_circumference"]), waist=mm(.824 * body_m["waist_circumference"]), hips=mm(.796 * body_m["hip_circumference"]), shoulderToShoulder=mm(.300 * k),
             biceps=mm(.250 * (.5 * k + .5 * body_m["chest_circumference"] / .90)), wrist=mm(.125 * k), neck=mm(.350 * (.5 * k + .5 * body_m["chest_circumference"] / .90)))
    # optional measurements of the size: the same proportions as above, relative to the average body they were tuned on
    for key, to, f in (("shoulder_width", "shoulderToShoulder", .77), ("upper_arm_circumference", "biceps", .94), ("neck_circumference", "neck", 1.17), ("wrist_circumference", "wrist", .83)):
        if body_m.get(key): m[to] = mm(f * body_m[key])
    opt = dict(sleeveLength=3.0 if sleeve == "long" else 0.9, fitWaist=True, chestEase=.05, waistEase=.08, hipsEase=.08, sleeveEase=.05, cuffEase=0, lengthBonus=.03, necklineDepth=.17)
    (out / "none.json").write_text('{"measurements": {}}')
    r = subprocess.run(["node", "draft_tshirt.mjs", str(out / "none.json")], cwd=S4, capture_output=True, text=True, timeout=120,
                       env=dict(os.environ, VFP_ARTIFACTS=str(out), VFP_SIZE_JSON=json.dumps(body_m), VFP_PATTERN_OPTIONS=json.dumps(opt), VFP_MEASUREMENTS_MM=json.dumps(m)))
    if r.returncode: raise RuntimeError("pattern drafting failed: " + r.stderr[-400:])
    f = out / "pattern/teagan_panels.json"; d = json.load(open(f)); sl = d["panels"]["sleeve"]; S = sl["points"]; L, w0, wh = S["hemRight"][1], S["bicepsRight"][0], S["hemRight"][0]
    w1 = 0.080 * k if sleeve == "long" else 0.92 * w0                                    # half the cuff
    def taper(q):
        x, y = q
        return [x * (w0 + (w1 - w0) * y / L) / (w0 + (wh - w0) * y / L), y] if y > 0 else [x, y * CAP_HEIGHT]
    ring, dense = sl["outline_m"], []                  # long straight edges need points along them to stay straight after tapering
    for p, q in zip(ring, ring[1:] + ring[:1]):
        n = max(1, int(np.hypot(q[0] - p[0], q[1] - p[1]) / 0.01)); dense += [[p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n] for i in range(n)]
    sl["outline_m"] = [taper(q) for q in dense]; sl["points"] = {n: taper(q) for n, q in S.items()}; d.update(cut="fitted", sleeve=sleeve); C.write_json(f, d)

class _Arm:
    """Centre line, axis and radius along the bent arm, from the shoulder joint."""
    def __init__(self, body, lm, side):
        n = "L" if side > 0 else "R"; self.q = q = np.array([lm[k + n] for k in ("shoulder_", "elbow_", "wrist_")], float); self.seg = seg = np.linalg.norm(np.diff(q, axis=0), axis=1); self.dirs = d = np.diff(q, axis=0) / seg[:, None]
        self.s = np.arange(0, seg.sum() + 0.06, 0.01); cen, ax, rad = [], [], []
        at = lambda t: q[0] + d[0] * t if t < seg[0] else q[1] + d[1] * (t - seg[0])
        for t in self.s:
            k = np.clip((t - seg[0]) / 0.08 + 0.5, 0, 1); x = d[0] * (1 - k) + d[1] * k; x /= np.linalg.norm(x); p = at(t); p2 = at(max(t, 0.07)); c, r = p, np.nan
            sec = body.section(plane_origin=p2, plane_normal=x)
            for l in ([np.asarray(e) for e in sec.discrete] if sec else []):
                if np.linalg.norm(l.mean(0) - p2) < 0.05 and t < seg.sum() - 0.01: c = l.mean(0) + (p - p2); r = np.linalg.norm(l - l.mean(0), axis=1).max()
            cen.append(c); ax.append(x); rad.append(r)
        rad = np.array(rad); ok = np.isfinite(rad)
        if not ok.any(): raise ValueError("could not find the arm on this body")
        self.cen, self.ax, self.rad = np.array(cen), np.array(ax), np.interp(self.s, self.s[ok], rad[ok])
    def girth(self, body, t):
        i = 0 if t < self.seg[0] else 1; return FC._arm_circumference(body, self.q[i], self.q[i + 1], [t if i == 0 else min(t - self.seg[0], self.seg[1] - 0.01)])

def assemble(R, bv, bf, lm):
    """Place the panels around the body (torso rows span half the body each, sleeves follow the bent arm). Returns (assembly, stretch each girth needs)."""
    P = R["panels_json"]["panels"]; body = trimesh.Trimesh(bv, bf, process=False); arms = {s: _Arm(body, lm, s) for s in (1, -1)}
    ys = np.linspace(P["front"]["points"]["armhole"][1], P["front"]["points"]["hem"][1] - 1e-4, 80); wt = np.array([FC._half_width(np.array(P["front"]["outline_m"]), y) for y in ys])
    S = P["sleeve"]["points"]; L, w0, w1 = S["hemRight"][1], S["bicepsRight"][0], S["hemRight"][0]; half = lambda y: w0 + (w1 - w0) * np.clip(y / L, 0, 1); a0 = {}
    def sleeve(v, shoulder, elbow, armpit_pt, radius, gap, side):
        A = arms[1 if side > 0 else -1]; cap = -v[:, 1].min(); b = a0[side] = float(max((armpit_pt - shoulder).dot(A.ax[0]), 0.5 * cap)); o = np.zeros((len(v), 3))      # room for at least half the cap: thinner triangles are dropped by the solver
        fit = min(1.0, (A.seg.sum() + 0.02 - b) / L)                                   # a sleeve longer than the arm starts evenly gathered and ends at the wrist
        for i, (x, y) in enumerate(v):
            t = np.clip(b + y * fit if y > 0 else b * (1 + y / cap), 0, A.s[-1])            # the cap is squeezed between shoulder and armpit, never inside the torso
            f = lambda T: np.array([np.interp(t, A.s, T[:, k]) for k in range(3)]); c, u = f(A.cen), f(A.ax); u /= np.linalg.norm(u)
            up = np.array([0, 1.0, 0]); up -= up.dot(u) * u; up /= np.linalg.norm(up); fr = np.cross(up, u); fr = -fr if fr[2] < 0 else fr
            th = np.pi * np.clip(x / half(max(y, 0)), -1, 1); o[i] = c + (np.interp(t, A.s, A.rad) + 0.012) * (np.cos(th) * up + np.sin(th) * fr)
        return o
    G = AS.assemble(R, bv, bf, lm, place_sleeve=sleeve, x_side=lambda y: float(np.interp(y, ys, wt)))
    gate = FC.check(R, bv, bf, lm, G["y_hps"])
    need = {k.split(" (")[0]: v["body_m"] / v["garment_m"] - 1 for k, v in gate["checks"].items() if v.get("applies") and k.split(" ")[0] in ("chest", "waist", "belly", "hip", "hem")}
    b = a0[max(a0)]                                     # along the arm: compare the sleeve with the arm at the same place
    for n, t in (("upper arm", b + 0.03), ("elbow", arms[1].seg[0] - 0.02), ("cuff", b + L)):
        if b < t <= b + L + 1e-6 and (g := arms[1].girth(body, t)) > 0: need[n] = g / (2 * half(t - b)) - 1
    return G, gate, {k: round(float(v), 4) for k, v in need.items()}

if __name__ == "__main__":                              # python -m vfp.fitted BODY.json short|long OUTDIR
    draft(json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3])
