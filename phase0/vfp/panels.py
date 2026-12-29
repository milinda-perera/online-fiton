"""Panel (2D pattern) -> triangle mesh + explicit seam pairs.  Platform-owned; no FreeSewing/solver imports.
Input: contracts-style panel JSON (metres, FreeSewing 2D coords with y DOWN).  Output: dict of arrays."""
import json, numpy as np
from scipy.spatial import Delaunay
from shapely.geometry import Polygon, Point
from shapely.prepared import prep

def _nearest(ring, pt):
    d = np.linalg.norm(ring - np.asarray(pt), axis=1); i = int(d.argmin()); return i, float(d[i])

def _path(ring, i, j, step):
    """indices i->j walking in direction `step` (+1/-1) around closed ring (inclusive)."""
    n = len(ring); out = [i]
    while out[-1] != j:
        out.append((out[-1] + step) % n)
    return ring[out]

def _arclen_resample(poly_pts, n):
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(poly_pts, axis=0), axis=1))]
    t = np.linspace(0, d[-1], n + 1)
    return np.c_[np.interp(t, d, poly_pts[:, 0]), np.interp(t, d, poly_pts[:, 1])], float(d[-1])

def edges_of_torso_panel(panel, fold_top, fold_bottom):
    """Split a half bodice panel into labelled edges (right half, x>=0) then mirror to the left half."""
    ring = np.array(panel["outline_m"]); P = panel["points"]
    idx = {}
    for name, key in [("foldTop", fold_top), ("hps", "neck"), ("shoulder", "shoulder"), ("underarm", "armhole"),
                      ("hemCorner", "hem"), ("foldBottom", fold_bottom)]:
        i, d = _nearest(ring, P[key]); assert d < 2e-4, (key, d); idx[name] = i
    # choose walking direction that goes foldTop -> hps without passing foldBottom first
    for step in (1, -1):
        seq = []; k = idx["foldTop"]
        for _ in range(len(ring)):
            seq.append(k); k = (k + step) % len(ring)
            if k == idx["foldTop"]: break
        pos = {v: p for p, v in enumerate(seq)}
        order = [pos[idx[n]] for n in ("hps", "shoulder", "underarm", "hemCorner", "foldBottom")]
        if order == sorted(order): break
    else:
        raise ValueError("cannot orient panel ring")
    names = ["neck", "shoulder", "armhole", "side", "hem"]
    ends = ["foldTop", "hps", "shoulder", "underarm", "hemCorner", "foldBottom"]
    E = {}
    for k, nm in enumerate(names):
        E[nm] = _path(ring, idx[ends[k]], idx[ends[k + 1]], step)
    return E

def _mirror(pts):
    q = pts.copy(); q[:, 0] *= -1; return q

def build_panel(label, edges_cycle, h, seam_n):
    """edges_cycle: list of (edge_name, pts[k,2]) in ring order. seam_n: dict edge_name-> n segments.
    Returns vertices2d, boundary index list per edge, triangles."""
    bpts, bidx = [], {}
    for nm, pts in edges_cycle:
        n = seam_n.get(nm) or max(1, int(round(np.sum(np.linalg.norm(np.diff(pts, axis=0), axis=1)) / h)))
        rs, _ = _arclen_resample(pts, n)
        start = len(bpts) if not bpts else len(bpts) - 1   # share corner with previous edge
        if bpts: rs = rs[1:]
        ids = list(range(len(bpts) - (1 if bpts else 0), len(bpts) - (1 if bpts else 0) + len(rs) + (1 if bpts else 0))) if False else None
        first = len(bpts)
        bpts.extend(rs.tolist())
        bidx[nm] = ([first - 1] if first else [0]) + list(range(first, first + len(rs)))
        if not first: bidx[nm] = list(range(0, len(rs)))
    bpts = np.array(bpts)
    # last edge ends at the first vertex (closed ring)
    if np.linalg.norm(bpts[-1] - bpts[0]) < 1e-9:
        bpts = bpts[:-1]
        for nm in bidx: bidx[nm] = [0 if i == len(bpts) else i for i in bidx[nm]]
    poly = Polygon(bpts); assert poly.is_valid, f"{label}: invalid polygon"
    # interior hex lattice
    minx, miny, maxx, maxy = poly.bounds; pp = prep(poly)
    pts = [];  dy = h * np.sqrt(3) / 2
    for r, y in enumerate(np.arange(miny + dy / 2, maxy, dy)):
        for x in np.arange(minx + (h / 2 if r % 2 else 0), maxx, h):
            p = Point(x, y)
            if pp.contains(p) and poly.exterior.distance(p) > 0.55 * h: pts.append((x, y))
    allp = np.vstack([bpts, np.array(pts)]) if pts else bpts
    tri = Delaunay(allp).simplices
    cen = allp[tri].mean(1)
    keep = np.array([pp.contains(Point(*c)) for c in cen])
    tri = tri[keep]
    # orient CCW in 2D (y-down coordinates => keep as is, normalise to positive signed area)
    a = allp[tri]; sa = (a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1])-(a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1])
    tri[sa < 0] = tri[sa < 0][:, ::-1]
    tri = tri[np.abs(sa) > 1e-9]   # collinear points on a straight seam can give zero-area hull slivers: no cloth in them, and they break the solver
    return allp, bidx, tri

def triangle_quality(v2, tri):
    a, b, c = v2[tri[:,0]], v2[tri[:,1]], v2[tri[:,2]]
    e = np.stack([np.linalg.norm(b-a,axis=1), np.linalg.norm(c-b,axis=1), np.linalg.norm(a-c,axis=1)],1)
    area = 0.5*np.abs((b[:,0]-a[:,0])*(c[:,1]-a[:,1])-(c[:,0]-a[:,0])*(b[:,1]-a[:,1]))
    # min angle via law of cosines
    s = e; cosA = (s[:,[1]]**2+s[:,[2]]**2-s[:,[0]]**2)/(2*s[:,1]*s[:,2])[:,None]
    cosB = (s[:,[0]]**2+s[:,[2]]**2-s[:,[1]]**2)/(2*s[:,0]*s[:,2])[:,None]
    cosC = (s[:,[0]]**2+s[:,[1]]**2-s[:,[2]]**2)/(2*s[:,0]*s[:,1])[:,None]
    ang = np.degrees(np.arccos(np.clip(np.concatenate([cosA,cosB,cosC],1),-1,1)))
    return dict(n_tri=int(len(tri)), min_angle_deg=float(ang.min()), p01_min_angle_deg=float(np.percentile(ang.min(1),1)),
                mean_edge_m=float(e.mean()), area_m2=float(area.sum()), degenerate=int((area < 1e-10).sum()))

def boundary_edges_present(tri, bpath):
    es = set()
    for t in tri:
        for k in range(3):
            a, b = int(t[k]), int(t[(k+1) % 3]); es.add((min(a,b), max(a,b)))
    miss = [(a,b) for a,b in zip(bpath[:-1], bpath[1:]) if (min(a,b), max(a,b)) not in es]
    return len(miss)

def build_tshirt(panels_json, h=0.025):
    d = json.load(open(panels_json)); P = d["panels"]
    front = edges_of_torso_panel(P["front"], "cfNeck", "cfHem")
    back  = edges_of_torso_panel(P["back"], "cbNeck", "cbHem")
    sl = P["sleeve"]; ring = np.array(sl["outline_m"]); SP = sl["points"]
    # ---- sleeve edges (x<0 = back, x>0 = front)
    iL, _ = _nearest(ring, SP["bicepsLeft"]); iR, _ = _nearest(ring, SP["bicepsRight"])
    hL, _ = _nearest(ring, SP["hemLeft"]); hR, _ = _nearest(ring, SP["hemRight"]); iT, _ = _nearest(ring, SP["sleeveTop"])
    # orient: walk from iT toward iR without hitting iL
    def walk(i, j, step):
        return _path(ring, i, j, step)
    for step in (1, -1):
        path = walk(iT, iR, step)
        if not any(np.allclose(p, ring[iL]) for p in path[1:-1]): break
    capFront = path; sideR = walk(iR, hR, step); hem = walk(hR, hL, step); sideL = walk(hL, iL, step); capBack = walk(iL, iT, step)
    # sanity: closing around ring
    # ---- seam segment counts (shared by both seam members)
    L = lambda p: float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
    nseg = lambda l: max(2, int(round(l / h)))
    seams_def = [("side_R", ("front", "side"), ("back", "side")),
                 ("shoulder_R", ("front", "shoulder"), ("back", "shoulder")),
                 ("side_L", ("front", "sideL"), ("back", "sideL")),
                 ("shoulder_L", ("front", "shoulderL"), ("back", "shoulderL"))]
    # mirrored (left) edges: reverse order & mirror x
    def mir(E):
        return {k + "L": _mirror(v)[::-1] if True else None for k, v in E.items()}
    fl, bl = mir(front), mir(back)
    # build full ring for torso panels, from foldTop going R-side down, to foldBottom, then L-side back up.
    def ring_edges(E, El):
        return [("neck", E["neck"]), ("shoulder", E["shoulder"]), ("armhole", E["armhole"]), ("side", E["side"]), ("hem", E["hem"]),
                ("hemL", El["hemL"]), ("sideL", El["sideL"]), ("armholeL", El["armholeL"]), ("shoulderL", El["shoulderL"]), ("neckL", El["neckL"])]
    nm = {}
    nm["side"] = nseg((L(front["side"]) + L(back["side"])) / 2)
    nm["shoulder"] = nseg((L(front["shoulder"]) + L(back["shoulder"])) / 2)
    nm["armhole_f"] = nseg(max(L(front["armhole"]), L(capFront)) )
    nm["armhole_b"] = nseg(max(L(back["armhole"]), L(capBack)))
    nm["sleeve_side"] = nseg((L(sideR) + L(sideL)) / 2)
    out = {}
    def sn(prefix, armn):
        return {"side": nm["side"], "sideL": nm["side"], "shoulder": nm["shoulder"], "shoulderL": nm["shoulder"],
                "armhole": armn, "armholeL": armn,}
    fv, fb, ft = build_panel("front", ring_edges(front, fl), h, sn("f", nm["armhole_f"]))
    bv, bb, bt = build_panel("back", ring_edges(back, bl), h, sn("b", nm["armhole_b"]))
    # sleeve ring: capBack, capFront, sideR, hem, sideL (cycle starting at iL)
    sv, sb, st = build_panel("sleeve", [("capBack", capBack), ("capFront", capFront), ("sideR", sideR), ("hem", hem), ("sideL", sideL)], h,
                             {"capBack": nm["armhole_b"], "capFront": nm["armhole_f"], "sideR": nm["sleeve_side"], "sideL": nm["sleeve_side"]})
    miss = {k: sum(boundary_edges_present(t, b[e]) for e in b) for k, (t, b) in {"front": (ft, fb), "back": (bt, bb), "sleeve": (st, sb)}.items()}
    # note: seam correspondence uses vertex order along each edge; orient to match
    def ids(b, e): return list(b[e])
    seams = []
    # front/back side seams: front R side goes underarm->hem, same for back, both going down => aligned
    for tag, e in (("side_R", "side"), ("side_L", "sideL")):
        fa, ba = ids(fb, e), ids(bb, e)
        assert len(fa) == len(ba), (tag, len(fa), len(ba))
        seams.append(dict(name=tag, a="front", b="back", pairs=list(zip(fa, ba))))
    for tag, e in (("shoulder_R", "shoulder"), ("shoulder_L", "shoulderL")):
        fa, ba = ids(fb, e), ids(bb, e)
        assert len(fa) == len(ba), (tag, len(fa), len(ba))
        seams.append(dict(name=tag, a="front", b="back", pairs=list(zip(fa, ba))))
    # sleeve underarm seam: sideR (biceps->hem) vs sideL (hem->biceps): reverse sideL
    sR, sL = ids(sb, "sideR"), ids(sb, "sideL")[::-1]
    assert len(sR) == len(sL)
    seams.append(dict(name="sleeve_underarm", a="sleeve", b="sleeve", pairs=list(zip(sR, sL))))
    meta = dict(h=h, seam_counts=nm, missing_boundary_edges=miss)
    return dict(front=(fv, fb, ft), back=(bv, bb, bt), sleeve=(sv, sb, st), seams_fb=seams,
                edges=dict(front=front, back=back, capFront=capFront, capBack=capBack), meta=meta, panels_json=d)
