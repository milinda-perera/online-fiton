"""Pattern drafted from the measurements of the garment itself, the way a tailor measures one that lies on the table. No body is involved.
Input metres: chest, waist, hip, hem, upper_sleeve and cuff all the way round; the others straight. `shoulder_width` is seam to seam, `sleeve_length` from the shoulder seam to the cuff,
heights (length, armhole_depth, waist_height, hip_height, neck_depth, back_neck_depth) from the highest shoulder point down. Only NEEDED must be given."""
import json, pathlib, sys
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq
from . import contracts as C
NEEDED = ("chest", "length", "shoulder_width", "sleeve_length", "hem")
LOOSE_SLEEVE = 0.25                                    # longest underarm seam the loose sleeve placement can handle (straight sleeve, bent arm)
class Impossible(ValueError): pass                     # message is shown to the shop

def defaults(g, stretch):
    """Typical values for what was not measured (from the FreeSewing Teagan sizes S-XL, loose and fitted cut)."""
    c = g["chest"]; g = dict(g); put = lambda k, v: g.setdefault(k, float(v))
    put("armhole_depth", (.150 + .094 * c) if stretch else (.152 + .070 * c)); put("upper_sleeve", (.077 + .297 * c) if stretch else (.154 + .188 * c))
    put("neck_width", min((.094 + .127 * c) if stretch else (.165 + .0725 * c), .62 * g["shoulder_width"])); put("neck_depth", .07 if stretch else .10); put("back_neck_depth", min(.03, g["neck_depth"]))
    if "waist" in g: put("waist_height", .43)
    if "hip" in g: put("hip_height", g.get("waist_height", .43) + .20)
    return g

def bezier(p, n=24):
    t = np.linspace(0, 1, n + 1)[:, None]; p = np.asarray(p, float); return (1 - t) ** 3 * p[0] + 3 * (1 - t) ** 2 * t * p[1] + 3 * (1 - t) * t * t * p[2] + t ** 3 * p[3]
length = lambda p: float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
cm = lambda v: f"{v * 100:.0f} cm"

def draft(given, stretch=False, relaxed=False):
    """relaxed: a knit cut with room (T-shirt, sweatshirt): shaped like the loose cut, but its sleeves may be long and it is placed on the body like a knit."""
    miss = [k for k in NEEDED if not given.get(k)]
    if miss: raise Impossible("measure also: " + ", ".join(k.replace("_", " ") for k in miss))
    g = defaults({k: v for k, v in given.items() if v}, stretch and not relaxed); c, L, A, s, n = g["chest"] / 4, g["length"], g["armhole_depth"], g["shoulder_width"] / 2, g["neck_width"] / 2
    if n > s - .02: raise Impossible(f"the neckline ({cm(2*n)} wide) must be at least 4 cm narrower than the shoulders ({cm(2*s)})")
    if s > c + .06: raise Impossible(f"the shoulders ({cm(2*s)}) are too wide for a chest of {cm(4*c)} all the way round. Was the chest measured on one side only? Then double it")
    drop = .235 * (s - n)
    if A < drop + .10: raise Impossible(f"the armhole is too shallow; it needs at least {cm(drop + .10)}")
    if L < A + .08: raise Impossible(f"the garment must reach at least 8 cm below the armhole, so {cm(A + .08)} long")
    for k in ("neck_depth", "back_neck_depth"):
        if g[k] > A + .05: raise Impossible(f"the {k.replace('_', ' ')} goes too far below the armhole")
    rows = [("armhole", A, g["chest"])] + [(k, g[k + "_height"], g[k]) for k in ("waist", "hip") if k in g] + [("hem", L, g["hem"])]
    for (a, ya, _), (b, yb, _) in zip(rows, rows[1:]):
        if yb < ya + .03: raise Impossible(f"the {b} must be at least 3 cm below the {a} (they are at {cm(yb)} and {cm(ya)}). For a short garment, leave out the measurements it does not reach")
    y = np.array([r[1] for r in rows]); w = np.array([r[2] / 4 for r in rows]); ys = np.unique(np.r_[np.linspace(A, L, max(3, int((L - A) / .01))), y]); side = np.c_[PchipInterpolator(y, w)(ys) if len(y) > 2 else np.interp(ys, y, w), ys]
    arm = bezier([(s, drop), (s - .02, drop + .55 * (A - drop)), (min(s, c) - .01 + .2 * max(c - s, 0), A), (c, A)]); seam = length(arm)
    # the sleeve cap is made exactly as long as the armhole, half for the front and half for the back
    b, u = g["upper_sleeve"] / 2, None; cap = lambda h: bezier([(0, -h), (.5 * b, -h), (.5 * b, 0), (b, 0)])
    if length(cap(.02)) > seam: raise Impossible(f"the upper sleeve ({cm(2*b)} round) is too wide for the armhole. Make it {cm(2 * .97 * seam)} or less, or the armhole deeper")
    h = brentq(lambda v: length(cap(v)) - seam, .02, .6); u = g["sleeve_length"] - h
    if u < .02: raise Impossible(f"the sleeve is too short: with this armhole and upper sleeve it must be at least {cm(np.ceil((h + .02) * 100) / 100)} from the shoulder seam. A wider upper sleeve allows a shorter one")
    if not stretch and u > LOOSE_SLEEVE: raise Impossible(f"this sleeve is too long for the no-stretch fabric: at most {cm(np.floor((h + LOOSE_SLEEVE) * 100) / 100)} from the shoulder seam. Long sleeves need the stretch fabric")
    if "cuff" not in g: short = (.92 if stretch and not relaxed else 1.) * 2 * b; g["cuff"] = float(np.interp(u, [.25, .45], [short, min(short, .09 + .09 * g["chest"])]))
    if g["cuff"] > 1.6 * 2 * b: raise Impossible(f"the cuff ({cm(g['cuff'])}) is much wider than the upper sleeve ({cm(2*b)}); flared sleeves are not supported")
    k = g["cuff"] / 2; m = max(2, int(u / .01)); under = np.c_[np.linspace(b, k, m + 1), np.linspace(0, u, m + 1)]; mir = lambda p: p[::-1] * [-1, 1]; half = cap(h)
    def torso(depth, name):
        neck = bezier([(0, depth), (.62 * n, depth), (n, .45 * depth), (n, 0)]); ring = np.vstack([neck, [[s, drop]], arm[1:], side[1:], [[0, L]]])
        return dict(id=name, outline_m=ring.tolist(), points={("cfNeck" if name == "front" else "cbNeck"): [0, depth], "neck": [n, 0], "hps": [n, 0], "shoulder": [s, drop], "armhole": [c, A], "hem": [g["hem"] / 4, L], ("cfHem" if name == "front" else "cbHem"): [0, L]})
    sleeve = np.vstack([half, under[1:], mir(under), mir(half)[1:-1]])
    pts = dict(sleeveTop=[0, -h], bicepsRight=[b, 0], bicepsLeft=[-b, 0], hemRight=[k, u], hemLeft=[-k, u])
    return dict(schema_version="1.0", source=dict(name="vfp/tailor", version="1"), units="m", coordinate_system="2D, x right, y DOWN; panel-local origin", cut="fitted" if stretch else "tailored",
                asked_finished_m={k: v for k, v in given.items() if v}, finished_m={k: round(float(v), 5) for k, v in g.items()}, panels=dict(front=torso(g["neck_depth"], "front"), back=torso(g["back_neck_depth"], "back"), sleeve=dict(id="sleeve", outline_m=sleeve.tolist(), points=pts)))

if __name__ == "__main__":                              # python -m vfp.tailor GARMENT.json loose|stretch|relaxed|strappy OUTDIR   (exit code 3: these measurements cannot be sewn, reason on stderr)
    from vfp import strappy, tailor      # by name: this file runs as __main__, whose Impossible is a different class
    try: g = json.load(open(sys.argv[1])); d = strappy.draft(g) if sys.argv[2] == "strappy" else tailor.draft(g, sys.argv[2] != "loose", sys.argv[2] == "relaxed")
    except tailor.Impossible as e: print(e, file=sys.stderr); sys.exit(3)
    o = pathlib.Path(sys.argv[3]) / "pattern"; o.mkdir(parents=True, exist_ok=True); C.write_json(o / "teagan_panels.json", d)
