"""Close-fitting top with thin straps and shaped cups (cut="strappy"): lower front, back, two cup pieces per side, two straps. Stretch fabric only.
Pieces are drawn the way they lie on the body ("worn"), then `_full` makes the cups larger on the flat pattern, which gives them their round shape.
Input metres: chest, waist, hip and hem all the way round; heights from the top of the strap on the shoulder. Pattern coordinates: x right, y down, x = 0 in the middle."""
import numpy as np, trimesh
from scipy.interpolate import PchipInterpolator
from . import assemble as AS, fitcheck as FC, measure as M, panels as PN
from .tailor import Impossible, bezier, cm
NEEDED = ("chest", "length", "hem"); W = .012            # strap width
DEPTH = .262                                             # shoulder to underbust seam in size M; the other heights follow it
PANELS = ("front", "back", "cup_inner_L", "cup_inner_R", "cup_outer_L", "cup_outer_R", "strap_L", "strap_R")

def _finish(given):
    miss = [k for k in NEEDED if not given.get(k)]
    if miss: raise Impossible("measure also: " + ", ".join(miss))
    g = {k: float(v) for k, v in given.items() if v}; g.setdefault("underbust_depth", DEPTH * (g["chest"] / .73) ** .5); g.setdefault("strap_length", .42 * (g["underbust_depth"] / DEPTH))
    if "waist" in g: g.setdefault("waist_height", max(.31 * g["underbust_depth"] / DEPTH, g["underbust_depth"] + .035))
    if "hip" in g: g.setdefault("hip_height", g.get("waist_height", .31) + .23)
    return g

def _shape(g):
    """Curves of the right half as worn."""
    k = g["underbust_depth"] / DEPTH; c = g["chest"] / 4; xs = .118 * g["chest"]; yt, yc, A, yS, yu = .135 * k, .205 * k, .195 * k, .232 * k, g["underbust_depth"]
    rows = [("underarm", A, g["chest"])] + [(n, g[n + "_height"], g[n]) for n in ("waist", "hip") if n in g] + [("hem", g["length"], g["hem"])]
    for (a, ya, _), (b, yb, _) in zip(rows, rows[1:]):
        if yb < ya + .03: raise Impossible(f"the {b} must be at least 3 cm below the {a} (they are at {cm(yb)} and {cm(ya)} from the top of the strap)")
    if g["length"] < yu + .06: raise Impossible(f"the top must reach at least 6 cm below the seam under the bust, so {cm(yu + .06)} from the top of the strap")
    y = np.array([r[1] for r in rows]); w = np.array([r[2] / 4 for r in rows]); half = PchipInterpolator(y, w) if len(y) > 2 else (lambda v: np.interp(v, y, w)); width = lambda v: half(np.clip(v, A, g["length"]))
    y0, xS = yc + .012, float(width(yS)); m = (8 * yu - y0 - yS) / 6; ub = bezier([(0, y0), (.22 * xS, m), (.70 * xS, m), (xS, yS)], 60)
    xp = xs + .004; up = np.array([xp, np.interp(xp, ub[:, 0], ub[:, 1])]); cut = np.searchsorted(ub[:, 0], xp)
    return dict(k=k, c=c, A=A, yS=yS, xs=xs, yt=yt, yc=yc, L=g["length"], width=width, ub=ub, ub_in=np.vstack([ub[:cut], up]), ub_out=np.vstack([up, ub[cut:]]),
                prin=np.linspace(up, [xs, yt], 12), neck=bezier([(xs, yt), (xs - .030, yt + .012 * k), (.036, yc - .042 * k), (0, yc)]), arm=bezier([(xs + W, yt), (xs + W + .010, yt + .038 * k), (c - .045, A - .004), (c, A)]))

def _full(s, v, inner):
    """Flat cup pattern from its worn shape: wider at the seam over the bust, deeper towards the seam under it."""
    x, y = v.T; p = s["prin"][::-1]; t = np.clip((y - s["yt"]) / (p[-1, 1] - s["yt"]), 0, 1); xp = np.interp(y, p[:, 1], p[:, 0]); b = .012 * s["k"] * np.sin(np.pi * t ** .8 * .82) 
    X = x * (1 + b / xp) if inner else s["c"] - (s["c"] - x) * (1 + b / (s["c"] - xp))
    U = np.interp(x, s["ub"][:, 0], s["ub"][:, 1]); return np.c_[X, y + .016 * s["k"] * np.sin(np.pi * np.clip(x / s["c"], 0, 1)) * np.clip((y - s["yt"]) / (U - s["yt"]), 0, 1) ** 2]

def build(d, h=.015):
    """Pattern -> meshes. Returns {panel: (worn xy, flat xy, triangles)} and the seams as pairs of (panel, vertex)."""
    g, h = d["finished_m"], .72 * h; s = _shape(g); L = lambda p: FC._edge_len(p); n = lambda p: max(2, round(L(p) / h)); mir = lambda p: p[::-1] * [-1, 1]
    side = lambda a, b: np.array([[float(s["width"](v)), v] for v in np.linspace(a, b, 40)]); up, lo = side(s["A"], s["yS"]), side(s["yS"], s["L"]); hem = np.array([[lo[-1, 0], s["L"]], [0, s["L"]]])
    N = dict(ub_in=n(s["ub_in"]), ub_out=n(s["ub_out"]), up=n(up), lo=n(lo), prin=n(s["prin"]), strap=1, ctr=1); N |= {k + "L": v for k, v in N.items()}
    both = lambda E: E + [(k + "L", mir(p)) for k, p in E[::-1]]; top = bezier([(0, s["A"] + .014), (.3 * s["c"], s["A"] + .014), (.7 * s["c"], s["A"] + .008), (s["c"], s["A"])]); xb = .98 * s["xs"]; at = lambda x: np.array([[x, np.interp(x, top[:, 0], top[:, 1])]])
    tin, tst, tout = np.vstack([top[top[:, 0] < xb], at(xb)]), np.vstack([at(xb), at(xb + W)]), np.vstack([at(xb + W), top[top[:, 0] > xb + W]])
    P, B = {}, {}; miss = 0
    def add(name, E, flat=None):
        nonlocal miss
        v, b, t = PN.build_panel(name, E, h, N); miss += sum(PN.boundary_edges_present(t, b[e]) for e in b); P[name], B[name] = (v, v if flat is None else flat(v), t), b
    add("front", both([("ub_in", s["ub_in"]), ("ub_out", s["ub_out"]), ("lo", lo), ("hem", hem)])); add("back", both([("tin", tin), ("strap", tst), ("tout", tout), ("up", up), ("lo", lo), ("hem", hem)]))
    add("cup_inner_R", [("ctr", np.array([[0, s["yc"]], s["ub"][0]])), ("ub_in", s["ub_in"]), ("prin", s["prin"]), ("neck", s["neck"])], lambda v: _full(s, v, True))
    add("cup_outer_R", [("ub_out", s["ub_out"]), ("up", up[::-1]), ("arm", s["arm"][::-1]), ("strap", np.array([[s["xs"] + W, s["yt"]], [s["xs"], s["yt"]]])), ("prin", s["prin"][::-1])], lambda v: _full(s, v, False))
    for k in ("cup_inner", "cup_outer"): v, f, t = P[k + "_R"]; P[k + "_L"], B[k + "_L"] = (v * [-1, 1], f * [-1, 1], t[:, ::-1]), B[k + "_R"]
    m = max(8, round(g["strap_length"] / W)); y = np.linspace(0, g["strap_length"], m + 1); v = np.vstack([np.c_[0 * y, y], np.c_[0 * y + W, y]]); a = np.arange(m); t = np.vstack([np.c_[a, a + m + 1, a + 1], np.c_[a + 1, a + m + 1, a + m + 2]]); flip = lambda t: t[:, ::-1]
    for q in "RL": P["strap_" + q] = (v * [1 if q == "R" else -1, 1], v * [1 if q == "R" else -1, 1], t if q == "R" else flip(t))      # vertex i is on the inner edge, m + 1 + i on the outer edge; 0 = front
    S = []; J = lambda name, a, i, b, j: S.append(dict(name=name, pairs=[((a, int(x)), (b, int(y))) for x, y in zip(i, j, strict=True)])); f, b = B["front"], B["back"]
    for q in "RL":
        z = "" if q == "R" else "L"; w = (lambda i: list(i)) if q == "R" else (lambda i: list(i)[::-1]); ci, co = B["cup_inner_" + q], B["cup_outer_" + q]
        J("side_" + q, "front", w(f["lo" + z]), "back", w(b["lo" + z])); J("side_top_" + q, "cup_outer_" + q, co["up"][::-1], "back", w(b["up" + z])); J("under_inner_" + q, "cup_inner_" + q, ci["ub_in"], "front", w(f["ub_in" + z])); J("under_outer_" + q, "cup_outer_" + q, co["ub_out"], "front", w(f["ub_out" + z]))
        J("cup_" + q, "cup_inner_" + q, ci["prin"], "cup_outer_" + q, co["prin"][::-1]); J("strap_front_" + q, "strap_" + q, [m + 1, 0], "cup_outer_" + q, co["strap"]); J("strap_back_" + q, "strap_" + q, [m, 2 * m + 1], "back", w(b["strap" + z]))
    J("centre", "cup_inner_R", B["cup_inner_R"]["ctr"], "cup_inner_L", B["cup_inner_L"]["ctr"])
    return dict(panels=P, edges=B, seams=S, missing=int(miss), shape=s, pattern=d, h=h, strap=m)

def draft(given):
    g = _finish(given); s = _shape(g)
    if not .10 <= g["underbust_depth"] - 0 <= .45: raise Impossible("the seam under the bust must be 10 to 45 cm below the top of the strap")
    if not .25 <= g["strap_length"] <= .70: raise Impossible("the strap must be 25 to 70 cm long, from the cup over the shoulder to the back")
    d = dict(schema_version="1.0", source=dict(name="vfp/strappy", version="1"), units="m", coordinate_system="2D, x right, y DOWN; panel-local origin", cut="strappy", asked_finished_m={k: v for k, v in given.items() if v}, finished_m={k: round(v, 5) for k, v in g.items()})
    R = build(d, .015); out = {}
    for n, (v, f, t) in R["panels"].items():
        e = np.sort(np.vstack([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), 1); u, c = np.unique(e, axis=0, return_counts=True); nxt = {}
        for a, b in u[c == 1]: nxt.setdefault(int(a), []).append(int(b)); nxt.setdefault(int(b), []).append(int(a))
        o = [min(nxt)]; prev = None
        while True:
            q = [x for x in nxt[o[-1]] if x != prev][0]
            if q == o[0]: break
            prev = o[-1]; o.append(q)
        out[n] = dict(id=n, outline_m=np.round(f[o], 6).tolist(), points={})
    return d | dict(panels=out)

def _strap_path(body, p, q, y_hps, gap):
    """The way a strap lies from p (front) over the shoulder to q (back)."""
    d = (q - p) * [1, 0, 1]; l = np.linalg.norm(d); u = d / l; nrm = np.cross(u, [0, 1.0, 0]); sec = body.section(plane_origin=p, plane_normal=nrm); pts = np.vstack([np.asarray(e) for e in sec.discrete]); s = (pts - p) @ u
    m = (s > 0) & (s < l) & (pts[:, 1] > min(p[1], q[1])) & (pts[:, 1] < y_hps + .05); z = np.vstack([[0, p[1]], np.c_[s[m], pts[m, 1] + gap], [l, q[1]]]); z = z[np.lexsort((z[:, 1], z[:, 0]))]; H = []
    for a in z:                                             # upper hull: a strap under tension does not follow hollows
        while len(H) > 1 and (H[-1][0] - H[-2][0]) * (a[1] - H[-2][1]) - (H[-1][1] - H[-2][1]) * (a[0] - H[-2][0]) >= 0: H.pop()
        H.append(a)
    return np.array([p + a[0] * u + [0, a[1] - p[1], 0] for a in H])

def assemble(R, bv, bf, lm, gap=.010):
    """Place the pieces around the body. Returns (assembly, gate, stretch each girth needs); the straps are set to this body, within 8 cm below their full length."""
    body = trimesh.Trimesh(bv, bf, process=False); H = bv[:, 1].max(); s = R["shape"]; g = R["pattern"]["finished_m"]
    sel = (np.abs(np.abs(bv[:, 0]) - .10) < .015) & (np.abs(bv[:, 2] - lm["neck_base"][2]) < .08) & (bv[:, 1] > .8 * H) & (bv[:, 1] < lm["head"][1]); y_hps = float(bv[sel, 1].max()); ys = np.arange(y_hps - s["L"] - .03, y_hps + .02, .01); phis, tab, cen = AS._radial_table(body, ys); tab = np.vstack([tab.T, tab.T[:1]]).T; ph = np.r_[phis, np.pi]
    from scipy.interpolate import RegularGridInterpolator as RG
    rad = RG((ys, ph), tab, bounds_error=False, fill_value=None)
    def place(v, back):
        Y = y_hps - v[:, 1]; a = np.clip(v[:, 0] / s["width"](v[:, 1]), -1, 1) * np.pi / 2; a = np.pi - a if back else a; a = (a + np.pi) % (2 * np.pi) - np.pi; r = rad(np.c_[Y, a]) + gap; c = np.array([np.interp(Y, ys, cen[:, i]) for i in (0, 1)]).T
        return np.c_[c[:, 0] + r * np.sin(a), Y, c[:, 1] + r * np.cos(a)]
    pos, rest, pid, tris, off = {}, {}, [], [], {}
    for n in PANELS:
        if not n.startswith("strap"): pos[n] = place(R["panels"][n][0], n == "back"); rest[n] = R["panels"][n][1]
    m = R["strap"]; straps = {}
    for q in "RL":
        at = lambda nm, i: next(pos[b[0]][b[1]] for x in R["seams"] if x["name"] == nm + q for a, b in x["pairs"] if a[1] == i); path = [_strap_path(body, at("strap_front_", i), at("strap_back_", i + m), y_hps, gap) for i in (0, m + 1)]; l = np.mean([FC._edge_len(p) for p in path])
        straps[q] = L = float(np.clip(.96 * l, g["strap_length"] - .08, g["strap_length"])); pos["strap_" + q] = np.vstack([np.array([np.interp(np.linspace(0, 1, m + 1), np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))] / FC._edge_len(p), p[:, k]) for k in range(3)]).T for p in path]); rest["strap_" + q] = R["panels"]["strap_" + q][1] * [1, L / g["strap_length"]]
    allp = np.vstack([pos[n] for n in PANELS]); near = np.flatnonzero(trimesh.proximity.signed_distance(body, allp) > -.006)      # start clear of the skin everywhere
    if len(near): cp, _, ti = trimesh.proximity.closest_point(body, allp[near]); allp[near] = cp + .008 * body.face_normals[ti]
    k = 0
    for n in PANELS: off[n] = k; k += len(pos[n]); pid += [n] * len(pos[n]); tris.append(R["panels"][n][2] + off[n])
    seams = [dict(name=x["name"], pairs=[(off[a[0]] + a[1], off[b[0]] + b[1]) for a, b in x["pairs"]]) for x in R["seams"]]; ch, bm = {}, M.measure(bv, bf, .54 if "navel" in lm else .57)
    for n, y in {"chest (below underarm/armpit)": max(s["A"] + .005, y_hps - bm["chest_circumference"]["level_m"]), "underbust (seam under the bust)": g["underbust_depth"] + .01, "waist (body waist level)": y_hps - bm["waist_circumference"]["level_m"], **({"belly (body belly button level)": y_hps - lm["navel"][1]} if "navel" in lm else {}), "hip (body hip level)": y_hps - bm["hip_circumference"]["level_m"], "hem (1 cm above garment hem)": s["L"] - .01}.items():
        if not s["A"] <= y <= s["L"]: ch[n] = dict(applies=False, note="garment does not cover this level"); continue
        cup = 0.
        if y < s["yS"]: cup = 4 * .012 * s["k"] * float(np.sin(np.pi * .82 * np.clip((y - s["yt"]) / (g["underbust_depth"] - s["yt"]), 0, 1) ** .8))      # what the cups add
        w = 4 * float(s["width"](y)) + cup; b = M.circumference(body, y_hps - y, hull=n.startswith("hem")); ch[n] = dict(applies=True, level_m=float(y_hps - y), garment_m=w, body_m=float(b), ease_m=w - float(b)) if np.isfinite(b) else dict(applies=False, level_m=float(y_hps - y), note="no single torso loop on the body at this level")
    on = {n: v for n, v in ch.items() if v["applies"]}; worst = min(on, key=lambda n: on[n]["ease_m"]); gate = dict(method="flat-pattern circumference vs body circumference; tissue compression ignored", checks=ch, min_ease_m=on[worst]["ease_m"], limiting=worst, fits=on[worst]["ease_m"] >= 0, too_small=[dict(where=n, short_by_m=-v["ease_m"]) for n, v in on.items() if v["ease_m"] < 0], straps_set_to_m=straps)
    return dict(positions=allp, rest2d=np.vstack([rest[n] for n in PANELS]), triangles=np.vstack(tris), panel_ids=np.array(pid), offsets=off, seams=seams, y_hps=y_hps), gate, {n.split(" (")[0]: round(v["body_m"] / v["garment_m"] - 1, 4) for n, v in on.items()}
