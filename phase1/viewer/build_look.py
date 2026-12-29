"""Builds phase1/viewer/look/: hair for the figure in the 3D view. Every body has the same mesh, so this is made once and fits all.
usage: phase0/.venv/bin/python phase1/viewer/build_look.py
uv.bin     uint16 u,v for the three corners of every body triangle
scalp.png  where hair grows; coloured like the hair, so no skin shows between the strands
hair_*.bin strands: uint16 triangle, uint8 a, b (place on that triangle), int16 x, y, z (0.1 mm from there), 6 points per strand
The mask of the ears comes from MakeHuman/MPFB (CC0), delivered with Anny."""
import pathlib, sys, numpy as np, trimesh
from PIL import Image, ImageFilter
R = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(R / "phase0")); from vfp.anny_adapter import AnnyAdapter
import anny
OUT = pathlib.Path(__file__).resolve().parent / "look"; OUT.mkdir(exist_ok=True); D = pathlib.Path(anny.__file__).parent / "data/mpfb2/textures"; N = 2048; rng = np.random.default_rng(7)
ad = AnnyAdapter(); m = ad.model; F = ad.faces; P = dict(gender=.5); V = ad.generate(P); LM = {k: np.array(v) for k, v in ad.landmarks(P).items()}
uv = m.texture_coordinates.numpy().astype(float)[m.face_texture_coordinate_indices.numpy()]; assert (m.faces.numpy() == F).all()
(np.clip(np.stack([uv[..., 0], 1 - uv[..., 1]], -1), 0, 1) * 65535).round().astype("<u2").tofile(OUT / "uv.bin")
part = trimesh.graph.connected_component_labels(trimesh.Trimesh(V, F, process=False).edges, node_count=len(V)); size = np.bincount(part); eyes = [i for i in np.flatnonzero(size == 72)]
# ---- position of every texel on the body
pos = np.full((N, N, 3), np.nan, np.float32); tri = np.full((N, N), -1, np.int32); px = np.stack([uv[..., 0] * N, (1 - uv[..., 1]) * N], -1)
for f, q in enumerate(px):
    lo, hi = np.floor(q.min(0)).astype(int) - 1, np.ceil(q.max(0)).astype(int) + 2; lo = np.clip(lo, 0, N - 1); hi = np.clip(hi, 1, N)
    X, Y = np.meshgrid(np.arange(lo[0], hi[0]) + .5, np.arange(lo[1], hi[1]) + .5); d = (q[1, 1] - q[2, 1]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 1] - q[2, 1])
    if abs(d) < 1e-9: continue
    a = ((q[1, 1] - q[2, 1]) * (X - q[2, 0]) + (q[2, 0] - q[1, 0]) * (Y - q[2, 1])) / d; b = ((q[2, 1] - q[0, 1]) * (X - q[2, 0]) + (q[0, 0] - q[2, 0]) * (Y - q[2, 1])) / d; c = 1 - a - b
    e = .02 if np.ptp(q) > 3 else .3; ok = (a > -e) & (b > -e) & (c > -e); w = np.stack([a, b, c], -1)[ok]; s = (slice(lo[1], hi[1]), slice(lo[0], hi[0]))
    pos[s][ok] = w @ V[F[f]]; tri[s][ok] = f
have = tri >= 0; p = np.nan_to_num(pos); mask = lambda n: np.asarray(Image.open(D / f"mpfb_{n}.jpg").convert("L"), np.float32) / 255
smooth = lambda x, a, b: (lambda t: t * t * (3 - 2 * t))(np.clip((x - a) / (b - a), 0, 1)); blur = lambda a, r: np.asarray(Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), np.float32) / 255
mid = np.mean([V[part == i].mean(0) for i in eyes], 0)      # between the eyes
def bleed(a, h, n=10):      # colours continue a little past the edge of each island, so no line shows at the seams
    a, h = a.copy(), h.copy()
    for _ in range(n):
        s = np.zeros_like(a); k = np.zeros(h.shape, np.float32)
        for ax, d in ((0, 1), (0, -1), (1, 1), (1, -1)): hh = np.roll(h, d, ax); s += np.roll(a, d, ax) * hh[..., None]; k += hh
        new = ~h & (k > 0); a[new] = s[new] / k[new][:, None]; h |= new
    return a
# ---- hair
skin = trimesh.Trimesh(V, F[part[F[:, 0]] == part[F[0, 0]] if size[part[F[0, 0]]] > 9999 else part[F[:, 0]] == np.argmax(size)], process=False); keep = np.flatnonzero(part[F[:, 0]] == np.argmax(size)); skin = trimesh.Trimesh(V, F[keep], process=False)
top_y = V[:, 1].max(); C = np.array([0, mid[1] + .035, mid[2] - .085])      # middle of the head
def hairline(d):      # d: unit directions from C. >0 where hair grows (degrees inside the line)
    az = np.degrees(np.arctan2(np.abs(d[:, 0]), d[:, 2])); el_ = np.degrees(np.arcsin(np.clip(d[:, 1], -1, 1)))
    return el_ - np.interp(az, [0, 25, 42, 54, 64, 74, 84, 96, 108, 125, 180], [23, 23, 17, 4, -8, -22, -24, -11, -30, -44, -46])
def surface(o): q, _, t = trimesh.proximity.closest_point(skin, o); return q, t
from scipy.spatial import cKDTree
earV = np.zeros(len(V), bool); q_ = np.clip((uv * [1, -1] + [0, 1]) * N, 0, N - 1).astype(int); earV[F[blur(mask("ears"), 3)[q_[..., 1], q_[..., 0]] > .3]] = True
hv = np.flatnonzero((part == np.argmax(size)) & ~earV & (V[:, 1] > C[1] - .13)); rel = V[hv] - C; rad = np.linalg.norm(rel, axis=1); ok_ = (rad > .06) & ((rel[:, 2] < .03) | (rel[:, 1] > 0)); tree, rad = cKDTree(rel[ok_] / rad[ok_][:, None]), rad[ok_]
def hit(d):      # where the ray from the middle of the head leaves the skin
    e, k = tree.query(d, 6); w = 1 / (e + .01) ** 2; return C + d * ((rad[k] * w).sum(1) / w.sum(1))[:, None]
def save(name, S):      # S: strands x 6 x 3
    q, t = surface(S.reshape(-1, 3)); A, B, Cc = (V[F[keep[t]][:, i]] for i in range(3)); bc = trimesh.triangles.points_to_barycentric(np.stack([A, B, Cc], 1), q); ab = np.clip((bc[:, :2] * 255).round(), 0, 255); base = ab[:, :1] / 255 * A + ab[:, 1:] / 255 * B + (1 - ab.sum(1, keepdims=True) / 255) * Cc
    rec = np.zeros(len(q), [("f", "<u2"), ("a", "u1"), ("b", "u1"), ("d", "<i2", 3)]); rec["f"] = keep[t]; rec["a"], rec["b"] = ab.T; rec["d"] = np.clip((S.reshape(-1, 3) - base) * 1e4, -32000, 32000).round(); rec.tofile(OUT / f"hair_{name}.bin"); print(name, len(S), "strands", rec.nbytes // 1024, "KB")
def roots(n):
    d = rng.normal(size=(n * 3, 3)); d /= np.linalg.norm(d, axis=1)[:, None]; h = hairline(d); ok = rng.random(len(d)) < np.clip(h / 4, 0, 1); return d[ok][:n], h[ok][:n]
def close():
    d, h = roots(20000); q = hit(d); nrm = d; u = smooth(d[:, 1], .05, .9); back = np.stack([.30 * u + .25 * d[:, 0], -(1 - u), -.30 - .7 * u], 1)
    back -= (back * nrm).sum(1)[:, None] * nrm; back /= np.linalg.norm(back, axis=1)[:, None] + 1e-9; up = smooth(d[:, 1], .1, .85); L = (.010 + .024 * up) * np.clip(h / 22, .35, 1) * rng.uniform(.75, 1.15, len(d)); t = np.linspace(0, 1, 6)[None, :, None]
    lift = (.16 + .34 * up)[:, None, None]; wob = rng.normal(size=(len(d), 1, 3)) * .13; return q[:, None] + L[:, None, None] * (nrm[:, None] * lift * (2 * t - t * t) + (back[:, None] + wob) * t * (1 - .15 * t)) + nrm[:, None] * .0008
def tied():
    d, h = roots(13000); K = np.array([0, .30, -1.]); K /= np.linalg.norm(K); knot = hit(K[None])[0]; t = np.linspace(0, 1, 6); om = np.arccos(np.clip(d @ K, -1, .9999)); so = np.sin(om) + 1e-6; end = rng.uniform(.55, 1, len(d)); S = np.zeros((len(d), 6, 3)); lay = rng.random(len(d))
    for i, x in enumerate(t * 1.0):
        w = x * end; e = (np.sin((1 - w) * om) / so)[:, None] * d + (np.sin(w * om) / so)[:, None] * K; e[:, 1] += .10 * np.sin(np.pi * w) * (d[:, 2] > -.2); e /= np.linalg.norm(e, axis=1)[:, None]; S[:, i] = hit(e) + e * (.0012 + (.0045 + .0045 * lay) * np.sin(np.pi * np.clip(w * .75 + .06, 0, 1)))[:, None]
    n = 4200; c = knot + K * .014; e1 = np.array([1., 0, 0]); e2 = np.cross(K, e1); th = rng.uniform(0, 2 * np.pi, n); r = .036 * np.sqrt(rng.uniform(.01, 1, n)); B = np.zeros((n, 6, 3)); sp = rng.uniform(.8, 1.5, n)      # the bun: strands wound around its middle
    for i, x in enumerate(t): a = th + x * sp; rr = r * (1 + .05 * np.sin(3 * a + r * 160)); z = .024 * np.sqrt(np.clip(1 - (rr / .039) ** 2, 0, 1)) + .0022 * np.sin(4 * a + r * 260); B[:, i] = c + rr[:, None] * (np.cos(a)[:, None] * e1 + np.sin(a)[:, None] * e2) + z[:, None] * K
    skirt = rng.random(n) < .55; B[skirt] -= (rng.uniform(.002, .026, n)[:, None, None] * K)[skirt]      # and its side, down to the head
    return np.concatenate([S, B])
dd = p - C; dd = dd / (np.linalg.norm(dd, axis=-1, keepdims=True) + 1e-9); scalp = np.zeros((N, N), np.float32); hh_ = have & (p[..., 1] > LM["head"][1] - .06) & (np.maximum(tri, 0) < len(F)); scalp[hh_] = np.clip(hairline(dd[hh_]) / 5, 0, 1); scalp *= 1 - blur(mask("ears"), 3)
Image.fromarray((bleed(scalp[..., None], have)[..., 0] * 255).astype(np.uint8)).save(OUT / "scalp.png", optimize=True)
save("short", close()); save("tied", tied())
print({f.name: f.stat().st_size // 1024 for f in OUT.iterdir()})
