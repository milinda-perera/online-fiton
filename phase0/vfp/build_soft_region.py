"""Makes soft_region.npz: the vertices that the body model's cup-size control moves, and how far a flat chest curves there. Run again only if the body model changes. usage: python -m vfp.build_soft_region (in phase0, with .venv)"""
import numpy as np
from .anny_adapter import AnnyAdapter
from .soft import REGION, Soft
a = AnnyAdapter(); base = {k: .5 for k in a.PARAMS} | dict(gender=1.0)
big, small = (a._forward({**base, "cupsize": c})["rest_vertices"][0].numpy() for c in (1., 0.)); d = np.linalg.norm(big - small, axis=1); r = np.flatnonzero((d > .05 * d.max()) & (np.abs(big[:, 0]) > 1e-5))
flat = Soft(a.generate({**base, "gender": 0.0}), a.faces, r).above      # the chest of the average man: ribs and muscle
np.savez_compressed(REGION, vertices=r.astype(np.int32), ribs=flat.astype(np.float32)); print(len(r), "vertices")
