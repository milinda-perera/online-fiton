"""Independent, mesh-only anthropometry (no dependency on any body model).

Input: vertices (N,3) float, faces (M,3) int, in metres, Y-up.
Circumferences are perimeters of a planar cross-section loop (tape-measure on the
torso: the loop nearest the body's vertical axis with the largest area).
"""
import numpy as np, trimesh
from scipy.spatial import ConvexHull

def _loops_at_height(mesh, y):
    """Closed (x, z) loops of the mesh at height y; the first point is repeated at the end. Same result as trimesh's section(), about 10x faster:
    a body needs hundreds of slices for every step of the fit."""
    c = getattr(mesh, "_slices", None)
    if c is None:
        v, f = np.asarray(mesh.vertices), np.asarray(mesh.faces); h = v[:, 1][f]; c = mesh._slices = (v, f, h.min(1), h.max(1))
    v, f, lo, hi = c; f = f[(lo <= y) & (hi > y)]                 # "above" means strictly above, so a vertex exactly on the plane is no special case
    if not len(f): return []
    a = f; b = f[:, [1, 2, 0]]; cross = (v[a, 1] > y) != (v[b, 1] > y); a, b = a[cross], b[cross]      # two edges of every triangle, row by row
    lo_, hi_ = np.minimum(a, b), np.maximum(a, b); key, first, idx = np.unique(lo_ * len(v) + hi_, return_index=True, return_inverse=True)
    p, q = v[lo_[first]], v[hi_[first]]; k = ((y - p[:, 1]) / (q[:, 1] - p[:, 1]))[:, None]; pts = (p + k * (q - p))[:, [0, 2]]
    near = [[] for _ in key]
    for m, n in idx.reshape(-1, 2).tolist(): near[m].append(n); near[n].append(m)
    out, seen = [], [False] * len(key)
    for s in range(len(key)):
        if seen[s]: continue
        loop, at = [s], s; seen[s] = True
        while (nxt := next((n for n in near[at] if not seen[n]), None)) is not None: seen[nxt] = True; loop.append(nxt); at = nxt
        if len(loop) >= 3: out.append(pts[loop + [s]])
    return out

def _poly_area(p):
    x, z = p[:, 0], p[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(z, -1)) - np.dot(z, np.roll(x, -1)))

def _perimeter(p):
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())

def torso_loop(mesh, y):
    """Closed cross-section loop of the torso at height y (largest-area loop whose
    centroid is within 6 cm of the vertical axis x=0)."""
    best = None
    for p in _loops_at_height(mesh, y):
        c = p.mean(axis=0)
        if abs(c[0]) > 0.06:
            continue
        a = _poly_area(p)
        if best is None or a > best[0]:
            best = (a, p)
    return None if best is None else best[1]

def circumference(mesh, y, hull=False):
    p = torso_loop(mesh, y)
    if p is None:
        return float("nan")
    if hull:
        h = ConvexHull(p); p = p[np.append(h.vertices, h.vertices[0])]
    return _perimeter(p)

def leg_circumference(mesh, y):
    """Mean perimeter of the two leg loops at height y (hands beside the legs are smaller and further out)."""
    out = []
    for s in (1, -1):
        c = [p for p in _loops_at_height(mesh, y) if 0.02 < s * p.mean(axis=0)[0] < 0.25]
        if c: out.append(_perimeter(max(c, key=_poly_area)))
    return float(np.mean(out)) if out else float("nan")

def armpit_level(mesh, y0, H):
    """Lowest height (scanning up from 0.62H) at which the torso loop absorbs the arms,
    detected as a >12% jump in loop x-extent between consecutive 0.4%H steps."""
    prev = None
    for y in y0 + H * np.arange(0.62, 0.86, 0.004):
        p = torso_loop(mesh, y)
        if p is None:
            continue
        w = np.ptp(p[:, 0])
        if prev is not None and w > 1.12 * prev:
            return float(y)
        prev = w
    return float(y0 + 0.75 * H)

def crotch_level(mesh, y0, H):
    """First height (scanning up from 0.40H) where both legs join into one loop."""
    for y in y0 + H * np.arange(0.40, 0.60, 0.002):
        if torso_loop(mesh, y) is not None:
            return float(y)
    return float(y0 + 0.47 * H)

def measure(vertices, faces, hip_top=0.57):
    """Return dict name -> {value, unit, method, level_m}. hip_top: where the search for the widest hips ends, as a share of the height;
    lower for someone with a measured belly, whose underside would otherwise count as the hips."""
    mesh = trimesh.Trimesh(vertices, faces, process=False)
    y0, y1 = vertices[:, 1].min(), vertices[:, 1].max()
    H = y1 - y0
    res = {"stature": dict(value=float(H), unit="m", method="bbox_y_extent")}

    def soft(ys, vals, mode, tau=0.003):
        """Soft extremum over slice levels: exponentially weighted (tau metres) so the value and level vary
        continuously with body shape instead of jumping between discrete slices (needed for stable fitting)."""
        ok = np.isfinite(vals)
        if not ok.any():
            return float("nan"), float("nan")
        ys, vals = ys[ok], vals[ok]
        ext = vals.max() if mode == "max" else vals.min()
        w = np.exp((vals - ext) / tau) if mode == "max" else np.exp((ext - vals) / tau)
        return float((w * vals).sum() / w.sum()), float((w * ys).sum() / w.sum() - y0)

    ya = armpit_level(mesh, y0, H)
    ys = np.linspace(ya - 0.07 * H, ya - 0.005 * H, 31)
    v, lv = soft(ys, np.array([circumference(mesh, y) for y in ys]), "max")
    res["chest_circumference"] = dict(value=v, unit="m", level_m=lv,
        method="soft-max (tau 3 mm) torso-only loop perimeter between armpit-0.07H and armpit-0.005H", armpit_level_m=float(ya - y0))
    ys = y0 + H * np.linspace(0.58, 0.68, 41)
    v, lv = soft(ys, np.array([circumference(mesh, y) for y in ys]), "min")
    res["waist_circumference"] = dict(value=v, unit="m", level_m=lv, method="soft-min (tau 3 mm) torso loop perimeter in 0.58-0.68 stature")
    yc = crotch_level(mesh, y0, H)
    ys = np.linspace(yc + 0.03 * H, y0 + hip_top * H, 31)
    v, lv = soft(ys, np.array([circumference(mesh, y) for y in ys]), "max")
    res["hip_circumference"] = dict(value=v, unit="m", level_m=lv,
        method="soft-max (tau 3 mm) torso loop perimeter between crotch+0.03H and %.2fH" % hip_top, crotch_level_m=float(yc - y0))
    return res
