import os, sys, time, json, numpy as np, pathlib, platform, resource
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from vfp.anny_adapter import AnnyAdapter
from vfp import measure as M, contracts as C
import torch, anny
out = pathlib.Path(os.environ.get("VFP_ARTIFACTS") or pathlib.Path(__file__).resolve().parents[1] / "artifacts") / "body"; out.mkdir(parents=True, exist_ok=True)
t=time.time(); ad = AnnyAdapter(); print("adapter load s", round(time.time()-t,1))
t=time.time(); v = ad.generate({}); gen_s=time.time()-t
f = ad.faces
print("verts", v.shape, "tris", f.shape, "gen s", round(gen_s,2)); print("bbox", v.min(0), v.max(0))
# orientation sanity: front of face/toes should be +Z. Toe tips: lowest-y verts' max-|z| side
low = v[v[:,1] < 0.03]; print("foot-region z range", low[:,2].min(), low[:,2].max(), "(toes forward => max z >> 0)")
t=time.time(); m = M.measure(v, f); meas_s=time.time()-t
for k,x in m.items(): print(k, round(x["value"],4), x.get("level_m"))
print("measure s", round(meas_s,2))
# cross-check height with Anny's own anthropometry (reference only)
with torch.no_grad():
    o = ad.model(pose_parameters=torch.eye(4)[None,None].repeat(1,ad.model.bone_count,1,1), phenotype_kwargs={k:.5 for k in ad.PARAMS})
    ref = anny.anthropometry.Anthropometry(ad.model)(o["rest_vertices"])
print("anny.anthropometry height", float(ref["height"]), "waist", float(ref["waist_circumference"]), "(ours:", m["stature"]["value"], m["waist_circumference"]["value"], ")")
# Fit
targets = json.loads(os.environ["VFP_TARGETS"]) if os.environ.get("VFP_TARGETS") else {"stature":1.75, "chest_circumference":0.98, "waist_circumference":0.84, "hip_circumference":0.96}
e0 = {k: m[k]["value"]-targets[k] for k in targets if k in m}
t=time.time(); gender = float(os.environ.get("VFP_GENDER", 0.0))
p, mf, ef, hist = ad.fit_person(targets, gender); fit_s=time.time()-t
print("fit s", round(fit_s,1), "evals", len(hist)); print("params", p)
for k in targets: print(f"{k}: target {targets[k]:.3f} final {mf[k]['value']:.3f} err {ef[k]*100:+.2f}cm")
vf = ad.generate(p)
mesh_out = out / "body_fitted.glb"
import trimesh
tm = trimesh.Trimesh(vf, f, process=False); tm.export(mesh_out)
np.savez_compressed(out/"body_fitted.npz", vertices=vf.astype(np.float32), faces=f.astype(np.int32))
tm0 = trimesh.Trimesh(v, f, process=False); tm0.export(out/"body_default.glb")
rep = dict(schema_version=C.SCHEMA_VERSION, body_id="body_phase0_01", model=dict(name="anny", version="0.6.2", topology="anny", rig="anny", commit="8f35dc2df1c4062fd2fae86734f9705de50c0c2b"),
  geometry=dict(format="glb", uri=str(mesh_out.name), sha256=C.sha256(mesh_out), **C.COORD, vertex_count=int(len(vf)), triangle_count=int(len(f))),
  pose="anny_rest_A_like", phenotype_params=p, targets_m=targets,
  measurements={k:dict(value=mf[k]["value"], unit="m", method=mf[k]["method"]) for k in mf},
  fit_quality=dict(errors_m=ef, max_abs_error_m=max(abs(x) for x in ef.values()), initial_errors_m=e0, status="accepted" if max(abs(x) for x in ef.values())<0.01 else "needs_review"),
  timing_s=dict(model_load=None, generate=gen_s, measure=meas_s, fit=fit_s, fit_evals=len(hist)),
  environment=dict(cpu=platform.processor() or platform.machine(), cores=16, torch=torch.__version__, python=platform.python_version(), cuda_available=torch.cuda.is_available()))
rep["landmarks_m"]=ad.landmarks(p)
C.write_json(out/"body_fitted.meta.json", rep); print("wrote", out)
