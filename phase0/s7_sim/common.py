import os, json, numpy as np, pathlib
A = pathlib.Path(os.environ.get("VFP_ARTIFACTS") or pathlib.Path(__file__).resolve().parents[1] / "artifacts")

def load_inputs():
    b = np.load(A / "body/body_fitted.npz"); g = np.load(A / "garment/tshirt_M_mesh.npz")
    sew = json.load(open(A / "garment/sewing.json"))
    return b["vertices"].astype(np.float64), b["faces"].astype(np.int64), g, sew

def weld(positions, tris, pairs_lists):
    """Union-find over seam vertex pairs. Returns (welded_positions, welded_tris, old2new)."""
    n = len(positions); parent = list(range(n))
    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]; a = parent[a]
        return a
    for pairs in pairs_lists:
        for a, b in pairs:
            ra, rb = find(a), find(b)
            if ra != rb: parent[rb] = ra
    roots = np.array([find(i) for i in range(n)]); uniq, inv = np.unique(roots, return_inverse=True)
    wp_ = np.zeros((len(uniq), 3)); cnt = np.zeros(len(uniq))
    np.add.at(wp_, inv, positions); np.add.at(cnt, inv, 1); wp_ /= cnt[:, None]
    return wp_, inv[tris], inv

def prepare(g, sew):
    """Weld seams; return dict with welded 3D positions/tris, per-corner panel indices and (orientation-unified) 2D rest coords."""
    pos = g["positions"].astype(np.float64); tris = g["triangles"].astype(np.int64); rest2d = g["rest2d"].astype(np.float64).copy()
    pid = g["panel_ids"]; tri_panel = pid[tris[:, 0]]
    wpos, wtris, old2new = weld(pos, tris, [s["vertex_pairs"] for s in sew["seams"]])
    panel_tris = tris.copy()
    zc = wpos[:, 2].mean()
    c = wpos[wtris].mean(1); out = np.c_[c[:, 0], np.zeros(len(c)), c[:, 2] - zc]
    n3 = np.cross(wpos[wtris[:,1]]-wpos[wtris[:,0]], wpos[wtris[:,2]]-wpos[wtris[:,0]])
    side = np.sign((n3 * out).sum(1))
    def area2(pt):
        a = rest2d[pt]; return (a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1]) - (a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1])
    rel = np.sign(area2(panel_tris)) * side; mirrored = []
    for name in np.unique(pid):
        m = tri_panel == name
        if np.median(rel[m]) < 0: rest2d[pid == name, 0] *= -1; mirrored.append(str(name))
    flip = np.zeros(len(side), bool)
    for name in np.unique(pid):
        m = tri_panel == name; flip[m] = np.median(side[m]) < 0
    wtris = wtris.copy(); wtris[flip] = wtris[flip][:, ::-1]; panel_tris[flip] = panel_tris[flip][:, ::-1]
    a2 = area2(panel_tris); assert (a2 > 0).all(), "mixed 2D orientation"
    # repair near-degenerate initial 3D triangles (solver builders drop them): deterministic ~1 mm nudge of non-seam vertices
    seam_v = np.unique(np.concatenate([old2new[np.array(x["vertex_pairs"]).ravel()] for x in sew["seams"]]))
    free = ~np.isin(np.arange(len(wpos)), seam_v); rng = np.random.default_rng(0); nudged = 0
    for _ in range(30):
        ar = np.linalg.norm(np.cross(wpos[wtris[:,1]]-wpos[wtris[:,0]], wpos[wtris[:,2]]-wpos[wtris[:,0]]), axis=1) / 2
        bad = np.flatnonzero(ar < 3e-5)
        if not len(bad): break
        vs = np.unique(wtris[bad].ravel()); vs = vs[free[vs]]
        if not len(vs): break
        wpos[vs] += rng.normal(0, 1e-3, (len(vs), 3)); nudged += len(vs)
    return dict(nudged_vertices=nudged, wpos=wpos, wtris=wtris, panel_tris=panel_tris, rest2d=rest2d, old2new=old2new, mirrored=mirrored, flip=flip)
