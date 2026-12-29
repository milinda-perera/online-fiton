import sys, pathlib, time, numpy as np, torch, anny
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); from vfp import measure as M
from vfp.anny_adapter import _R
m = anny.Anny(local_changes="default").to(dtype=torch.float32); F = m.get_triangular_faces().numpy()
P = torch.eye(4)[None, None].repeat(1, m.bone_count, 1, 1)
def gen(loc):
    with torch.no_grad():
        v = m(pose_parameters=P, phenotype_kwargs={k: .5 for k in m.phenotype_labels}, local_changes_kwargs=loc)["rest_vertices"][0].numpy().astype(float) @ _R.T
    v[:, 1] -= v[:, 1].min(); return v
t = time.time(); v = gen({}); print("gen s", round(time.time() - t, 2))
names = ["stature", "chest_circumference", "waist_circumference", "hip_circumference"]
base = M.measure(v, F); print("base", [round(base[n]["value"], 3) for n in names])
for lab in ["measure-bust-circ-incr", "measure-waist-circ-incr", "measure-hips-circ-incr", "torso-scale-depth-incr", "hip-scale-horiz-incr"]:
    for val in (-1.0, 1.0):
        r = M.measure(gen({lab: val}), F); print(f"{lab:26s} {val:+.0f}", [f"{(r[n]['value'] - base[n]['value']) * 100:+.1f}" for n in names], "cm")
