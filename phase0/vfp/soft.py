"""Soft breasts: how the skin moves under the pull of close-fitting cloth. Everything else on the body stays hard.
The tissue between skin and chest wall is a layer of columns: pressing a column shortens it, sliding shears it, neighbours hold on to each other, and each breast
keeps its volume, so what is pushed in at one place comes out at another. The stiffness is the measured breast tissue of Sun et al. 2021 (Fibers and Polymers,
doi 10.1007/s12221-021-0878-0, table 2, one woman): very soft at first, stiffer the more it is pressed. This is an estimate of the shape, not a medical model.
Only numpy and scipy: run_newton.py uses it while the cloth settles."""
import pathlib
import numpy as np
from scipy.spatial import cKDTree
REGION = pathlib.Path(__file__).with_name("soft_region.npz")      # vertices of the body model that belong to the breasts, made by build_soft_region.py
C10, C01, C11, C20, C02 = 50., 52., 375., 780., 630.              # Mooney-Rivlin, Pa
UNDER = .008                   # tissue left between the chest wall and the estimated chest wall under the breast, metres: assumed
MIN_BULGE = .010               # flatter than this: nothing to press
MAX_PRESS = .6                 # a column is never pressed to less than 40% of its length

def stiffness(eps):
    """Secant Young's modulus (Pa) of tissue shortened by the share eps."""
    l = 1 - np.clip(eps, 1e-3, MAX_PRESS); a, b = l * l + 2 / l - 3, 2 * l + 1 / (l * l) - 3
    return 2 * (l - l ** -2) * (C10 + C11 * b + 2 * C20 * a + (C01 + C11 * a + 2 * C02 * b) / l) / (l - 1)
def normals(v, f):
    n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]); N = np.zeros_like(v); A = np.zeros(len(v))
    for i in range(3): np.add.at(N, f[:, i], n); np.add.at(A, f[:, i], np.linalg.norm(n, axis=1) / 6)
    return N / np.maximum(np.linalg.norm(N, axis=1), 1e-12)[:, None], A

class Soft:
    def __init__(self, v, f, vertices=None):
        r, ribs = (np.load(REGION)[k] for k in ("vertices", "ribs")) if vertices is None else (vertices, 0.); self.idx = r; self.v0 = v.astype(float); self.f = f; k = len(r); at = -np.ones(len(v), int); at[r] = np.arange(k)
        e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0); e = e[(at[e] >= 0).any(1)]
        L = np.zeros((k, k)); B = np.zeros((k, 3))                  # surface spanned across the region: every point is the mean of its neighbours, the rim is fixed
        for a, b in e:
            for i, j in ((a, b), (b, a)):
                if at[i] >= 0:
                    L[at[i], at[i]] += 1
                    if at[j] >= 0: L[at[i], at[j]] -= 1
                    else: B[at[i]] += v[j]
        # ribs: how far a flat chest stands above that surface, as a share of the region's size; the rest is breast
        n, A = normals(self.v0, f); self.n, self.A = n[r], A[r]; above = ((self.v0[r] - np.linalg.solve(L, B)) * self.n).sum(1) / np.sqrt(self.A.sum()); bulge = np.maximum(above - ribs, 0) * np.sqrt(self.A.sum()); self.depth = bulge + UNDER; self.above = above; self.on = bool(bulge.max() > MIN_BULGE)
        self.side = np.sign(self.v0[r, 0]); ln = np.linalg.norm(self.v0[e[:, 0]] - self.v0[e[:, 1]], axis=1); self.e, self.ln, self.k = at[e], ln, k      # -1 in e: the fixed rim
        self.u = np.zeros((k, 3)); self.tree = cKDTree(self.v0[r]); self.load = np.zeros((k, 3))
        self.near = np.zeros((k, k))                                 # smooths the load over about one cloth triangle
        d = np.linalg.norm(self.v0[r][:, None] - self.v0[r][None], axis=2); self.near = np.exp(-(d / .012) ** 2) * (d < .036); self.near /= self.near.sum(0)
    def press(self, x, pull, mu):
        """Load on the skin: x are cloth points, pull the force (N) with which the cloth itself pulls each of them; at rest the skin carries it."""
        s = self.v0[self.idx] + self.u; d, i = cKDTree(s).query(x, k=3); near = (d[:, 0] < .03) & (np.abs(((x - s[i[:, 0]]) * self.n[i[:, 0]]).sum(1)) < .007)
        w = 1 / (d[near] + .002); w /= w.sum(1)[:, None]; F = np.zeros((self.k, 3))
        for j in range(3): np.add.at(F, i[near, j], w[:, j:j + 1] * pull[near])
        F = self.near @ F; push = np.maximum(-(F * self.n).sum(1), 0); T = F + ((-(F * self.n).sum(1))[:, None]) * self.n; t = np.linalg.norm(T, axis=1)      # cloth pushes, never pulls the skin outwards; it drags no more than friction allows
        self.load = -push[:, None] * self.n + T * np.minimum(1, mu * push / np.maximum(t, 1e-12))[:, None]
    def solve(self, relax=1.):
        """Move the skin towards rest under the present load."""
        k, n = self.k, self.n; E = stiffness(-(self.u * n).sum(1) / self.depth); G = E / 3; K = np.zeros((3 * k, 3 * k)); P = np.einsum("ij,il->ijl", n, n); I = np.eye(3); block = (self.A / self.depth)[:, None, None] * (E[:, None, None] * P + G[:, None, None] * (I - P))
        for i in range(k): K[3 * i:3 * i + 3, 3 * i:3 * i + 3] += block[i]
        for (a, b), l in zip(self.e, self.ln):                      # shear between neighbouring columns: G * depth * width / distance, on a mesh of about square cells
            q = [i for i in (a, b) if i >= 0]; g = np.mean([G[i] * self.depth[i] for i in q]) * .58
            for i in q: K[[3 * i, 3 * i + 1, 3 * i + 2], [3 * i, 3 * i + 1, 3 * i + 2]] += g
            if len(q) == 2:
                for c in range(3): K[3 * a + c, 3 * b + c] -= g; K[3 * b + c, 3 * a + c] -= g
        C = np.zeros((2, 3 * k))                                    # each breast keeps its volume
        for j, s in enumerate((-1, 1)): m = self.side == s; C[j, np.repeat(m, 3)] = (self.A[m, None] * n[m]).ravel()
        c = np.abs(np.diag(K)).mean() / np.abs(C).max(); M = np.block([[K, c * C.T], [c * C, np.zeros((2, 2))]]); x = np.linalg.solve(M, np.r_[self.load.ravel(), 0, 0])[:-2].reshape(k, 3)
        un = (x * n).sum(1); x += (np.maximum(un, -MAX_PRESS * self.depth) - un)[:, None] * n; self.u += relax * (x - self.u)
        p = self.v0[self.idx, 0] + self.u[:, 0]; keep = np.minimum(np.abs(self.v0[self.idx, 0]), .001); self.u[:, 0] += np.where(p * self.side < keep, keep * self.side - p, 0)      # the breasts may touch, not pass through each other
        return self.skin()
    def skin(self): v = self.v0.copy(); v[self.idx] += self.u; return v
    def report(self):
        """Millimetres. The bust point is the skin point that is furthest forward before dressing."""
        v, w = self.v0[self.idx], self.v0[self.idx] + self.u; m = [np.flatnonzero(self.side == s)[v[self.side == s, 2].argmax()] for s in (-1, 1)]; un = (self.u * self.n).sum(1); mm = lambda x: round(float(x) * 1000, 1); vol = lambda s: self._volume(s)
        return dict(max_pressed_in_mm=mm(-un.min()), max_pushed_out_mm=mm(un.max()), bust_points_apart_mm=[mm(np.linalg.norm(p[m[0]] - p[m[1]])) for p in (v, w)], bust_points_up_mm=mm((w - v)[m, 1].mean()),
                    volume_change_pct=[round(vol(s), 2) for s in (-1, 1)], push_n=round(float(np.linalg.norm(self.load, axis=1).sum()), 2), max_pressure_kpa=round(float((np.maximum(-(self.load * self.n).sum(1), 0) / self.A).max()) / 1000, 2))
    def _volume(self, s):
        r = self.idx[self.side == s]; m = np.isin(self.f, r).any(1); g = self.f[m]; a, b = self.v0, self.skin(); vol = lambda v: np.einsum("ij,ij->i", v[g[:, 0]] - c0, np.cross(v[g[:, 1]] - c0, v[g[:, 2]] - c0)).sum() / 6; c0 = a[r].mean(0) - [0, 0, .08]
        return 100 * (vol(b) - vol(a)) / (self.A[self.side == s] * self.depth[self.side == s]).sum()
