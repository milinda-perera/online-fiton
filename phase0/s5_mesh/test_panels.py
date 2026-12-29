import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np
from vfp import panels as PN
r = PN.build_tshirt("artifacts/pattern/teagan_panels.json", h=0.025)
print(r["meta"])
for k in ("front","back","sleeve"):
    v,b,t = r[k]; print(k, v.shape, t.shape, PN.triangle_quality(v,t), {e:len(i) for e,i in b.items()})
print([ (s["name"], len(s["pairs"])) for s in r["seams_fb"]])
