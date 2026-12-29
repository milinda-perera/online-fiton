import os, sys, pathlib, json, time; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import numpy as np, trimesh
from vfp import panels as PN, assemble as AS, contracts as C
A = pathlib.Path(os.environ.get("VFP_ARTIFACTS") or pathlib.Path(__file__).resolve().parents[1] / "artifacts")
H = float(sys.argv[1]) if len(sys.argv) > 1 else 0.025
body = np.load(A/"body/body_fitted.npz"); bv, bf = body["vertices"].astype(np.float64), body["faces"]
meta = json.load(open(A/"body/body_fitted.meta.json")); lm = {k: np.array(v) for k, v in meta["landmarks_m"].items()}
t=time.time(); D = json.load(open(A/"pattern/teagan_panels.json")); strappy = D.get("cut") == "strappy"
if strappy: from vfp import strappy as ST; R = ST.build(D, H); R["panels_json"] = D
else: R = PN.build_tshirt(A/"pattern/teagan_panels.json", h=H)
t1=time.time()-t
fitted = R["panels_json"].get("cut") == "fitted"; t=time.time()
if strappy: G, gate, need = ST.assemble(R, bv, bf, lm)
elif fitted:
    from vfp import fitted as FT
    G, gate, need = FT.assemble(R, bv, bf, lm)
elif R["panels_json"].get("cut") == "tailored":      # any width and shape: every row of the panel goes half way round the body
    from vfp import fitcheck as FC
    o, p = np.array(R["panels_json"]["panels"]["front"]["outline_m"]), R["panels_json"]["panels"]["front"]["points"]; ys = np.linspace(p["armhole"][1], p["hem"][1] - 1e-4, 80); ws = [FC._half_width(o, y) for y in ys]
    G = AS.assemble(R, bv, bf, lm, x_side=lambda y: float(np.interp(y, ys, ws)))
else: G = AS.assemble(R, bv, bf, lm)
t2=time.time()-t
pos=G["positions"]; print("verts", len(pos), "tris", len(G["triangles"]), "tri s", round(t1,2), "place s", round(t2,2))
print("bbox", pos.min(0).round(3), pos.max(0).round(3), "y_hps", round(G["y_hps"],3))
# initial penetration: signed distance of garment vertices to body
body_m = trimesh.Trimesh(bv, bf, process=False)
sd = trimesh.proximity.signed_distance(body_m, pos)   # + inside in trimesh
print("initial: verts inside body", int((sd>0).sum()), "max depth m", float(sd.max()), "min dist", float(-sd.max()))
for s in G["seams"]:
    p=np.array(s["pairs"]); d=np.linalg.norm(pos[p[:,0]]-pos[p[:,1]],axis=1); print(f"  seam {s['name']:22s} n={len(p):3d} init gap mean {d.mean()*100:5.1f} cm max {d.max()*100:5.1f} cm")
out = A/"garment"; out.mkdir(exist_ok=True, parents=True)
np.savez_compressed(out/"tshirt_M_mesh.npz", positions=pos.astype(np.float32), rest2d=G["rest2d"].astype(np.float32), triangles=G["triangles"].astype(np.int32), panel_ids=G["panel_ids"])
sew = dict(schema_version="1.0", garment_id="tshirt_teagan_phase0", units="m", construction_source=R["panels_json"]["source"],
           mesh_file="tshirt_M_mesh.npz", mesh_sha256=C.sha256(out/"tshirt_M_mesh.npz"), panel_offsets=G["offsets"],
           seams=[dict(name=s["name"], vertex_pairs=[[int(a),int(b)] for a,b in s["pairs"]]) for s in G["seams"]],
           mesh_stats=dict(h_target_m=H, **({k: PN.triangle_quality(p[1], p[2]) for k, p in R["panels"].items()} if strappy else {k: PN.triangle_quality(R[k][0], R[k][2]) for k in ("front","back","sleeve")})),
           coordinate_system=C.COORD)
C.write_json(out/"sewing.json", sew)
mat = dict(schema_version="1.0", name="cotton_jersey_UNCALIBRATED", areal_density_kg_m2=0.18, stretch_stiffness="solver-neutral placeholder",
           note="Fabric parameters are placeholders. Not measured. See project.md 6.3.")
C.write_json(out/"material.json", mat)
trimesh.Trimesh(pos, G["triangles"], process=False).export(out/"tshirt_initial.glb")
from vfp import fitcheck as FC
gate = dict(gate, stretch_needed=need) if fitted or strappy else FC.check(R, bv, bf, meta["landmarks_m"], G["y_hps"])
C.write_json(out/"fit_check.json", dict(schema_version="1.0", units="m", **gate))
print("fit check: fits=%s min ease %s cm (%s)" % (gate["fits"], None if gate["min_ease_m"] is None else round(gate["min_ease_m"]*100, 1), gate["limiting"]))
print("wrote", out)
