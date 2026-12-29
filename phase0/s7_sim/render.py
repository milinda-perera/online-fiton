import sys, numpy as np, pathlib, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent)); from common import *
d = sys.argv[1]; out = sys.argv[2]
bv, bf, g, sew = load_inputs(); r = np.load(A/d/"result.npz"); P = r["welded_positions"]; T = r["welded_tris"]
fig, ax = plt.subplots(1, 3, figsize=(15, 7))
views = [("front (x,y)", 0, 1, 2), ("side (z,y)", 2, 1, 0), ("top (x,z)", 0, 2, 1)]
for a, (t, i, j, k) in zip(ax, views):
    sub = bv[::6]; a.scatter(sub[:, i], sub[:, j], s=1, c="0.8")
    order = np.argsort(P[T].mean(1)[:, k]) 
    from matplotlib.collections import PolyCollection
    polys = P[T][:, :, [i, j]][order]; col = plt.cm.viridis(np.linspace(0, 1, len(T)))
    if k == 2: col = ["tab:blue"] * len(T)
    a.add_collection(PolyCollection(polys, facecolors="tab:blue", edgecolors="k", linewidths=0.15, alpha=0.55))
    a.set_aspect("equal"); a.set_title(t); a.autoscale()
plt.tight_layout(); plt.savefig(out, dpi=90)
