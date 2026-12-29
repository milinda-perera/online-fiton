"""Initial 3D placement of 2D panels around a body + seam list.  Solver-independent output."""
import numpy as np, trimesh
from shapely.geometry import LineString, MultiLineString, MultiPoint, Polygon
from . import measure as M

def _radial_table(body_mesh, ys, nphi=144, y0=0.0):
    """first-hit distance from the torso axis along direction phi (0=+Z front, +90deg=+X) at each height."""
    tab = np.full((len(ys), nphi), np.nan); cen = np.zeros((len(ys), 2))
    phis = np.linspace(-np.pi, np.pi, nphi, endpoint=False)
    last_c = None
    for k, y in enumerate(ys):
        sec = body_mesh.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0])
        if sec is None: cen[k] = last_c if last_c is not None else (0, 0); continue
        loops = [np.asarray(e)[:, [0, 2]] for e in sec.discrete if len(e) > 3]
        tl = M.torso_loop(body_mesh, y)
        c = tl.mean(axis=0) if tl is not None else (last_c if last_c is not None else np.array([0.0, 0.0]))
        if tl is None:  # below the crotch: go round BOTH legs (hull), else the hem starts between them and gets caught there
            legs = sorted((l for l in loops if abs(l[:, 0].mean()) < 0.25), key=lambda l: -Polygon(l).area)[:2]      # < 0.25 m: not the hands
            if legs:
                hull = np.asarray(MultiPoint(np.vstack(legs)).convex_hull.exterior.coords); loops = [hull]; c = (hull.min(axis=0) + hull.max(axis=0)) / 2
        last_c = c; cen[k] = c
        ml = MultiLineString([LineString(l) for l in loops])
        for j, p in enumerate(phis):
            d = np.array([np.sin(p), np.cos(p)])
            ray = LineString([tuple(c), tuple(c + 3.0 * d)])
            x = ml.intersection(ray)
            if x.is_empty: continue
            geoms = getattr(x, "geoms", [x])
            ds = [np.linalg.norm(np.array(g.coords[0]) - c) for g in geoms if g.geom_type == "Point"]
            ds += [np.linalg.norm(np.array(g.coords[0]) - c) for g in geoms if g.geom_type == "LineString"]
            if ds: tab[k, j] = min(ds)
    # fill gaps
    for k in range(len(ys)):
        m = np.isnan(tab[k])
        if m.all(): tab[k] = np.nanmean(tab) if not np.isnan(tab).all() else 0.1
        elif m.any(): tab[k, m] = np.interp(np.flatnonzero(m), np.flatnonzero(~m), tab[k, ~m], period=len(phis))
    return phis, tab, cen

def _heightfield(body_v, cell=0.005, ymax=9.0):
    body_v = body_v[body_v[:, 1] < ymax]
    ij = np.floor(body_v[:, [0, 2]] / cell).astype(int); H = {}
    for (i, j), y in zip(map(tuple, ij), body_v[:, 1]):
        if y > H.get((i, j), -9): H[(i, j)] = y
    return H, cell

def _top_y(hf, x, z, rad=0.02):
    H, cell = hf; best = -9; n = int(rad / cell) + 1
    ci, cj = int(np.floor(x / cell)), int(np.floor(z / cell))
    for di in range(-n, n + 1):
        for dj in range(-n, n + 1):
            best = max(best, H.get((ci + di, cj + dj), -9))
    return best

def place_torso(v2d, panel_kind, ys_tab, phis, tab, cen, y_hps, gap, xmax_of_y, hf=None, x_side=0.276, y_blend=(0.040, 0.085), zoff=0.012):
    """Map 2D panel vertices (FreeSewing coords, y down) to 3D. panel_kind 'front' or 'back'."""
    out = np.zeros((len(v2d), 3))
    for i, (x, yp) in enumerate(v2d):
        Y = y_hps - yp
        u = np.clip(x / (x_side(yp) if callable(x_side) else x_side), -1, 1)     # callable: half width of the panel at this height (shaped side seams)
        phi = u * np.pi / 2 if panel_kind == "front" else np.pi - u * np.pi / 2
        # wrap angle to [-pi, pi)
        phi = (phi + np.pi) % (2 * np.pi) - np.pi
        kf = np.interp(Y, ys_tab, np.arange(len(ys_tab)))
        k0 = int(np.floor(kf)); k1 = min(k0 + 1, len(ys_tab) - 1); w = kf - k0
        jf = (phi - phis[0]) / (phis[1] - phis[0]); j0 = int(np.floor(jf)) % len(phis); j1 = (j0 + 1) % len(phis); wj = jf - np.floor(jf)
        r = (1 - w) * ((1 - wj) * tab[k0, j0] + wj * tab[k0, j1]) + w * ((1 - wj) * tab[k1, j0] + wj * tab[k1, j1])
        c = (1 - w) * cen[k0] + w * cen[k1]
        d = np.array([np.sin(phi), np.cos(phi)])
        p = c + (r + gap) * d
        out[i] = (p[0], Y, p[1])
        if hf is not None and yp < y_blend[1] and abs(x) > 0.07:
            # shoulder region: drop from above onto the shoulder top so front/back meet on the shoulder line
            zc = cen[k0][1] + (zoff if panel_kind == "front" else -zoff)
            xt = x if True else x
            yt = _top_y(hf, xt, zc, rad=0.03)
            if yt < 0: continue
            yt += gap
            wt = 1.0 if yp <= y_blend[0] else 1 - (yp - y_blend[0]) / (y_blend[1] - y_blend[0])
            wt = wt * wt * (3 - 2 * wt)
            top = np.array([xt, yt, zc]); out[i] = wt * top + (1 - wt) * out[i]
    return out

def place_sleeve(v2d, shoulder, elbow, armpit_pt, radius, gap, side):
    """Wrap sleeve panel around the arm axis. side=+1 (body +x arm) or -1."""
    axis = elbow - shoulder; axis /= np.linalg.norm(axis)
    up = np.array([0, 1.0, 0]); e_up = up - up.dot(axis) * axis; e_up /= np.linalg.norm(e_up)
    e_fr = np.cross(e_up, axis); 
    if e_fr[2] < 0: e_fr = -e_fr
    a0 = (armpit_pt - shoulder).dot(axis)          # axial coordinate of the biceps line (sleeve y=0)
    half_b = 0.181 if True else None
    out = np.zeros((len(v2d), 3))
    xm = np.abs(v2d[:, 0]).max()
    for i, (x, y) in enumerate(v2d):
        th = np.pi * x / xm
        a = a0 + y
        out[i] = shoulder + a * axis + (radius + gap) * (np.cos(th) * e_up + np.sin(th) * e_fr)
    return out

def assemble(R, body_v, body_f, lm, gap=0.012, sleeve_radius=None, place_sleeve=None, x_side=0.276):
    """R = panels.build_tshirt() result.  Returns garment dict (positions, tris, rest2d, panel ids, seams)."""
    place_sleeve = place_sleeve or globals()["place_sleeve"]
    body = trimesh.Trimesh(body_v, body_f, process=False)
    H = body_v[:, 1].max()
    # high point shoulder level: top surface near neck
    sel = (np.abs(np.abs(body_v[:, 0]) - 0.10) < 0.015) & (np.abs(body_v[:, 2] - lm["neck_base"][2]) < 0.08) & (body_v[:, 1] > 0.8 * H) & (body_v[:, 1] < lm["head"][1])
    y_hps = float(body_v[sel, 1].max())
    ys_tab = np.arange(0.70, y_hps + 0.06, 0.01)
    phis, tab, cen = _radial_table(body, ys_tab)
    ad = M.armpit_level(body, 0.0, H)
    armpit_pt_L = None
    res = {}
    parts = []
    # row-extent function for each torso panel from its full outline (symmetric)
    def xmax_fn(v2d, b):
        ring = np.concatenate([v2d[b[e]] for e in ("neck", "shoulder", "armhole", "side", "hem")])
        ys = ring[:, 1]; xs = ring[:, 0]
        order = np.argsort(ys)
        # envelope: max x among ring pts within +-1cm rows
        def f(y):
            m = np.abs(ys - y) < 0.012
            return xs[m].max() if m.any() else xs.max()
        return f
    fv, fb, ft = R["front"]; bv, bb, bt = R["back"]; sv, sb, st = R["sleeve"]
    hf = _heightfield(body_v, ymax=y_hps + 0.012)
    P_front = place_torso(fv, "front", ys_tab, phis, tab, cen, y_hps, gap, xmax_fn(fv, fb), hf=hf, x_side=x_side)
    P_back = place_torso(bv, "back", ys_tab, phis, tab, cen, y_hps, gap, xmax_fn(bv, bb), hf=hf, x_side=x_side)
    # armpit points: lateral first-hit at armpit level
    kf = np.interp(ad, ys_tab, np.arange(len(ys_tab))); k = int(round(kf))
    jx = int(np.argmin(np.abs(phis - np.pi / 2)))
    armpit_pt = {+1: np.array([cen[k][0] + tab[k, jx], ad, cen[k][1]]),
                 -1: np.array([cen[k][0] - tab[k, int(np.argmin(np.abs(phis + np.pi / 2)))], ad, cen[k][1]])}
    # sleeve circumference (full width of sleeve panel at biceps) -> radius
    sleeve_width = sv[:, 0].max() - sv[:, 0].min(); r_s = sleeve_width / (2 * np.pi)
    P_sl = {s: place_sleeve(sv, np.array(lm["shoulder_L" if s > 0 else "shoulder_R"]),
                            np.array(lm["elbow_L" if s > 0 else "elbow_R"]), armpit_pt[s], r_s, 0.022, s) for s in (+1, -1)}
    # ---- concatenate
    pos, rest, pid, tris, offs = [], [], [], [], {}
    def add(name, P3, v2d, t):
        o = sum(len(p) for p in pos); offs[name] = o
        pos.append(P3); rest.append(v2d); pid.extend([name] * len(P3)); tris.append(t + o)
    add("front", P_front, fv, ft); add("back", P_back, bv, bt)
    add("sleeve_L", P_sl[+1], sv, st); add("sleeve_R", P_sl[-1], sv, st)
    pos = np.vstack(pos); rest = np.vstack(rest); tris = np.vstack(tris)
    seams = []
    for s in R["seams_fb"]:
        if s["name"] == "sleeve_underarm":
            for nm in ("sleeve_L", "sleeve_R"):
                seams.append(dict(name=f"{nm}_underarm", pairs=[(a + offs[nm], b + offs[nm]) for a, b in s["pairs"]]))
        else:
            seams.append(dict(name=s["name"], pairs=[(a + offs["front"], b + offs["back"]) for a, b in s["pairs"]]))
    # sleeve cap <-> armholes
    fa_R, fa_L = fb["armhole"], fb["armholeL"][::-1]   # both shoulder -> underarm
    ba_R, ba_L = bb["armhole"], bb["armholeL"][::-1]
    capF, capB = sb["capFront"], sb["capBack"][::-1]   # top -> underarm
    for nm, fa, ba in (("sleeve_L", fa_R, ba_R), ("sleeve_R", fa_L, ba_L)):
        assert len(fa) == len(capF) and len(ba) == len(capB), (len(fa), len(capF), len(ba), len(capB))
        seams.append(dict(name=f"{nm}_cap_front", pairs=[(a + offs["front"], b + offs[nm]) for a, b in zip(fa, capF)]))
        seams.append(dict(name=f"{nm}_cap_back", pairs=[(a + offs["back"], b + offs[nm]) for a, b in zip(ba, capB)]))
    # weld duplicate pair endpoints later in solver (zero-length springs)
    return dict(positions=pos, rest2d=rest, triangles=tris, panel_ids=np.array(pid), offsets=offs, seams=seams,
                y_hps=y_hps, armpit_level=ad, sleeve_radius=r_s)
