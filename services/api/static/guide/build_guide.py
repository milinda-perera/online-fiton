"""Writes the measuring guide: for each measurement, the tape line on the standard bodies (metres, same frame as the GLB).
usage: ../../../../phase0/.venv/bin/python build_guide.py   (run again if the standard bodies or the measuring code change)"""
import json, pathlib, shutil, sys
import numpy as np, trimesh
from scipy.spatial import ConvexHull
HERE = pathlib.Path(__file__).resolve().parent; R = HERE.parents[3]; sys.path.insert(0, str(R / "phase0"))
from vfp import measure as M
from vfp.anny_adapter import AnnyAdapter
AD = AnnyAdapter(); OFF = .005      # keep the line just above the skin
def girdle(p, y, hull=False):
    if hull: h = ConvexHull(p); p = p[np.append(h.vertices, h.vertices[0])]      # a tape spans hollows
    c = p.mean(0); d = p - c; p = c + d * (1 + OFF / np.linalg.norm(d, axis=1))[:, None]; return np.c_[p[:, 0], np.full(len(p), y), p[:, 1]]
def ring(t, a, b, dist):      # loop square to a limb or the neck
    ax = (b - a) / np.linalg.norm(b - a); o = a + ax * dist; l = min((np.asarray(e) for e in t.section(plane_origin=o, plane_normal=ax).discrete if len(e) > 3), key=lambda l: np.linalg.norm(l.mean(0) - o)); d = l - l.mean(0); return l.mean(0) + d * (1 + OFF / np.linalg.norm(d, axis=1))[:, None]
def surface(t, o, d):      # last surface point from o in direction d
    h, _, _ = t.ray.intersects_location(o[None], d[None]); return None if not len(h) else h[np.argmax((h - o) @ d)] + d * OFF
def thin(p, n=70): s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]; q = np.linspace(0, s[-1], n); return np.c_[tuple(np.interp(q, s, p[:, k]) for k in range(3))]
for who in ("female", "male"):
    d = R / f"phase1/out_{who}/_body/body"; b = np.load(d / "body_fitted.npz"); v = b["vertices"].astype(float); t = trimesh.Trimesh(v, b["faces"], process=False); H = v[:, 1].max()
    par = json.load(open(d / "body_fitted.meta.json"))["phenotype_params"]; m = AD.measure_all(par, AD.OPTIONAL); lm = {k: np.array(x) for k, x in AD.landmarks(par).items()}
    lv = {k: m[k + "_circumference"]["level_m"] for k in ("chest", "waist", "hip")}; crotch = m["inseam"]["value"]; back = np.array([0, 0, -1.]); S, E, W = lm["shoulder_L"], lm["elbow_L"], lm["wrist_L"]
    ub = min(np.arange(.05, .081, .01), key=lambda x: M.circumference(t, lv["chest"] - x)); leg = lambda y: girdle(max((p for p in M._loops_at_height(t, y) if .02 < p.mean(0)[0] < .25), key=M._poly_area), y)
    calf = max(np.arange(.17, .245, .015), key=lambda f: M.leg_circumference(t, f * H)); half = m["shoulder_width"]["value"] / 2 - .012
    across = [surface(t, np.array([x, S[1] + .015, S[2]]), back) for x in np.linspace(-half, half, 41)]; spine = [surface(t, np.array([0, y, .02]), back) for y in np.linspace(lm["neck_base"][1] + .01, lm["waist_back"][1], 30)]
    arm = []
    for a, e in ((S, E), (E, W)):
        ax = (e - a) / np.linalg.norm(e - a); up = np.array([.35, 1., 0]); up -= up @ ax * ax; up /= np.linalg.norm(up); arm += [surface(t, a + (e - a) * f, up) for f in np.linspace(0, 1, 16)]
    x = np.abs(v[:, 0]).max() + .06; neck = lm["head"] - lm["neck_base"]
    navel = m["belly_circumference"]["level_m"]
    line = dict(stature=[[x, 0, 0], [x, H, 0]], chest_circumference=girdle(M.torso_loop(t, lv["chest"]), lv["chest"], True), waist_circumference=girdle(M.torso_loop(t, lv["waist"]), lv["waist"], True), hip_circumference=girdle(M.torso_loop(t, lv["hip"]), lv["hip"], True),
        belly_circumference=girdle(M.torso_loop(t, navel), navel, True), underbust_circumference=girdle(M.torso_loop(t, lv["chest"] - ub), lv["chest"] - ub, True), shoulder_width=[p for p in across if p is not None], upper_arm_circumference=ring(t, S, E, .12), neck_circumference=ring(t, lm["neck_base"], lm["head"], .3 * np.linalg.norm(neck)),
        back_length=[p for p in spine if p is not None], arm_length=[p for p in arm if p is not None], wrist_circumference=ring(t, E, W, np.linalg.norm(W - E) - .015), inseam=[[0, crotch, .02], [0, 0, .02]], thigh_circumference=leg(crotch - .03 * H), calf_circumference=leg(calf * H))
    view = dict(shoulder_width="back", back_length="back", arm_length="side")
    out = {k: dict(line=np.round(thin(np.array(p, float)) if len(p) > 2 else np.array(p), 4).tolist(), view=view.get(k, "front"), closed=k.endswith("circumference")) for k, p in line.items()}
    (HERE / f"{who}.json").write_text(json.dumps(out, separators=(",", ":"))); shutil.copy(d / "body_fitted.glb", HERE / f"{who}.glb"); print(who, {k: round(float(m[k]["value"]) * 100, 1) for k in m})
