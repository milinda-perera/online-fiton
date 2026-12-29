import sys,pathlib; sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np, trimesh
from vfp.anny_adapter import AnnyAdapter; from vfp import measure as M
ad=AnnyAdapter()
for w in (0.0,0.5,1.0):
    v=ad.generate({"weight":w}); mesh=trimesh.Trimesh(v,ad.faces,process=False); H=v[:,1].max()
    print("weight",w)
    for fr in np.arange(0.44,0.58,0.01):
        y=fr*H; loops=M._loops_at_height(mesh,y); p=M.torso_loop(mesh,y)
        print(f"  {fr:.2f} nloops={len(loops)} torso_perim={M._perimeter(p) if p is not None else float('nan'):.3f} xext={np.ptp(p[:,0]) if p is not None else 0:.3f}")
