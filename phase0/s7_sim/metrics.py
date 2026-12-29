import sys, os, json, pathlib, numpy as np, trimesh
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import *
from vfp import measure as M
from vfp.distance import signed_distance
bv, bf, g, sew = load_inputs(); body = trimesh.Trimesh(bv, bf, process=False)
meta = json.load(open(A/"body/body_fitted.meta.json"))
bm = M.measure(bv, bf)
E = np.array([[0,1],[1,2],[2,0]])
def only_trembles(r):
    """Fast points do not always mean that the cloth still moves: where cloth lies folded on cloth, a few points can shake in place forever, and whether they are fast in the very last instant is chance.
    True if over the last 20 frames (1/3 s) practically all of the cloth stayed within 5 mm and no point left its place by more than 15 mm."""
    if "wander_m" not in r or int(r["wander_frames"]) < 20: return False
    w = r["wander_m"]; return bool(np.isfinite(w).all() and np.percentile(w, 99.5) < 0.005 and w.max() < 0.015)
def metrics(name):
    r = np.load(A/name/"result.npz"); run = json.load(open(A/name/"run.json")); bv, body = (globals()[k] for k in ("bv", "body"))
    if "body_vertices" in r: bv = r["body_vertices"]; body = trimesh.Trimesh(bv, bf, process=False)      # soft breasts: the body as the garment shaped it
    p = r["welded_positions"].astype(float); T = r["welded_tris"]; PT = r["panel_tris"]; R2 = r["rest2d"].astype(float)
    out = dict(solver=run["solver"], wall_s=run["wall_s"], cpu_s=run["cpu_s"], peak_rss_mb=run["peak_rss_mb"], frames=run["frames"], particles=run["particles"], tris=run["tris"],
               final_vmax_m_s=run["log"][-1]["vmax"], finite=bool(np.isfinite(p).all()))
    lo, hi = bv.min(0) - 0.3, bv.max(0) + 0.3
    if not out["finite"] or run["log"][-1]["vmax"] > 50:
        out["status"] = "FAILED (unstable/exploded)"; return out, p
    if (p < lo).any() or (p > hi).any():   # garment left the body: also avoids a huge rtree query on far points
        out["status"] = "FAILED (garment escaped the body region)"; return out, p
    if run.get("soft_body"): out["soft_body"] = run["soft_body"]
    if "wander_m" in r: out["wander"] = dict(max_m=float(r["wander_m"].max()), p99_5_m=float(np.percentile(r["wander_m"], 99.5)), n_gt_3mm=int((r["wander_m"] > 0.003).sum()))
    if run["log"][-1]["vmax"] > 0.5 and not only_trembles(r):
        out["status"] = "FAILED (not converged: final max speed %.2f m/s)" % run["log"][-1]["vmax"]; return out, p
    sd = signed_distance(body, p)          # + inside
    out["penetration"] = dict(n_vertices_inside=int((sd > 0).sum()), max_depth_m=float(max(sd.max(), 0)), min_clearance_m=float(-sd.max()), median_clearance_m=float(-np.median(sd)))
    names = np.empty(len(p), object)
    for i, n in enumerate(g["panel_ids"]): names[r["old2new"][i]] = str(n)
    out["penetration"]["by_panel"] = {n: dict(n_inside_gt_5mm=int(((sd > 0.005) & (names == n)).sum()), max_depth_m=float(max(sd[names == n].max(), 0)))
                                      for n in sorted(set(names))}
    l3 = np.linalg.norm(p[T[:, E[:, 0]]] - p[T[:, E[:, 1]]], axis=2); l2 = np.linalg.norm(R2[PT[:, E[:, 0]]] - R2[PT[:, E[:, 1]]], axis=2)
    s = l3 / l2; out["edge_strain_ratio"] = dict(mean=float(s.mean()), p95=float(np.percentile(s, 95)), max=float(s.max()), frac_gt_1p10=float((s > 1.10).mean()), frac_lt_0p90=float((s < 0.90).mean()))
    # largest principal stretch of every triangle, weighted by fabric area: "how much of the cloth is really being stretched"
    q, w = p[T], R2[PT]; D = np.stack([w[:,1]-w[:,0], w[:,2]-w[:,0]], 2); F = np.stack([q[:,1]-q[:,0], q[:,2]-q[:,0]], 2) @ np.linalg.inv(D)
    st = np.linalg.svd(F, compute_uv=False)[:, 0]; ar = 0.5*np.abs(np.linalg.det(D)); tp = g["panel_ids"][PT[:, 0]]; over = st > 1.03
    out["stretch"] = dict(area_frac_gt_3pct=float(ar[over].sum()/ar.sum()), area_frac_gt_5pct=float(ar[st > 1.05].sum()/ar.sum()), p99=float(np.percentile(st, 99)),
                          by_panel_area_frac_gt_3pct={str(k): float(ar[over & (tp == k)].sum()/ar[tp == k].sum()) for k in np.unique(tp)})
    o = np.argsort(st); cs = np.cumsum(ar[o]) / ar.sum(); out["stretch"]["area_percentiles"] = {str(k): float(st[o][min(np.searchsorted(cs, k / 100), len(o) - 1)] - 1) for k in (50, 90, 99)}
    lim = json.load(open(os.environ["VFP_FABRIC"])).get("max_stretch") if os.environ.get("VFP_FABRIC") else None
    if lim: out["stretch"].update(limit=lim, area_frac_over_limit=float(ar[st - 1 > lim].sum() / ar.sum()))
    a, b, c = p[T[:,0]], p[T[:,1]], p[T[:,2]]; n = np.cross(b-a, c-a); area = 0.5*np.linalg.norm(n, axis=1)
    cen = (a+b+c)/3; outw = np.c_[cen[:,0], np.zeros(len(cen)), cen[:,2]-p[:,2].mean()]
    out["mesh"] = dict(degenerate_tris=int((area < 1e-9).sum()), normals_pointing_inward_frac=float(((n*outw).sum(1) < 0).mean()), total_area_m2=float(area.sum()), rest_area_m2=float(0.5*np.abs((R2[PT[:,1],0]-R2[PT[:,0],0])*(R2[PT[:,2],1]-R2[PT[:,0],1])-(R2[PT[:,2],0]-R2[PT[:,0],0])*(R2[PT[:,1],1]-R2[PT[:,0],1])).sum()))
    gm = trimesh.Trimesh(p, T, process=False); ease = {}
    o2n = r["old2new"]; _s = {x["name"]: x["vertex_pairs"] for x in sew["seams"]}; uv = _s["sleeve_L_cap_front"][-1][0] if "sleeve_L_cap_front" in _s else _s["side_top_L"][0][0]      # the underarm point
    underarm_y = float(p[o2n[uv]][1]); hem_y = float(p[:, 1].min())
    levels = {"chest_(garment_underarm-0.03m)": underarm_y - 0.03, "waist_(body_waist_level)": bm["waist_circumference"]["level_m"], "hem_(garment_hem+0.03m)": hem_y + 0.03}
    for k, y in levels.items():
        gc = M.circumference(gm, y); bc = M.circumference(body, y)
        if np.isfinite(gc) and np.isfinite(bc):
            ease[k] = dict(level_m=float(y), body_m=float(bc), garment_m=float(gc), ease_m=float(gc - bc), ease_pct=float(100*(gc-bc)/bc))
        else:
            ease[k] = dict(level_m=float(y), body_m=None, garment_m=None, ease_m=None, ease_pct=None, note="no single torso loop at this level (e.g. below the crotch)")
    out["ease_circumference"] = ease
    out["hem_height_m"] = float(p[:,1].min()); out["status"] = "OK"
    return out, p
def main():
    res = {}; P = {}
    for n in ("sim_style3d", "sim_style3d_repeat", "sim_vbd", "sim_xpbd"):
        res[n], P[n] = metrics(n)
    a, b = P["sim_style3d"], P["sim_style3d_repeat"]; d = np.linalg.norm(a - b, axis=1)
    res["repeatability_style3d_A_vs_B"] = dict(max_vertex_diff_m=float(d.max()), rms_m=float(np.sqrt((d**2).mean())), bitwise_identical=bool(np.array_equal(a, b)))
    if "penetration" in res["sim_vbd"] and P["sim_vbd"].shape == a.shape:   # skip if VBD result is stale (different mesh)
        d2 = np.linalg.norm(a - P["sim_vbd"], axis=1); res["solver_agreement_style3d_vs_vbd"] = dict(rms_m=float(np.sqrt((d2**2).mean())), p95_m=float(np.percentile(d2, 95)), max_m=float(d2.max()))
    json.dump(res, open(A/"phase0_sim_metrics.json", "w"), indent=1); print(json.dumps(res, indent=1))

if __name__ == '__main__':
    main()
