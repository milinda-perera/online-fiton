import sys, time, json, pathlib, resource, numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import warp as wp, newton
from newton.solvers import style3d
from common import *
import trimesh
FRAMES = int(sys.argv[1]) if len(sys.argv) > 1 else 60
ITER = int(sys.argv[2]) if len(sys.argv) > 2 else 4
bv, bf, g, sew = load_inputs()
pos = g["positions"].astype(np.float64); tris = g["triangles"].astype(np.int64); rest2d = g["rest2d"].astype(np.float64)
pairs = [s["vertex_pairs"] for s in sew["seams"]]
wpos, wtris, old2new = weld(pos, tris, pairs)
# --- orientation: make 2D panel orientation and 3D outward orientation consistent, per panel
panel_tris = tris.copy()
pid = g["panel_ids"]; tri_panel = pid[tris[:, 0]]
axis_xz = np.array([0.0, 0.0]); 
def outward(tr):
    c = wpos[tr].mean(1); return np.c_[c[:, 0], np.zeros(len(c)), c[:, 2]] - np.array([0.0, 0.0, wpos[:, 2].mean()])
n3 = np.cross(wpos[wtris[:,1]]-wpos[wtris[:,0]], wpos[wtris[:,2]]-wpos[wtris[:,0]])
side = np.sign((n3 * outward(wtris)).sum(1))
a2 = rest2d[panel_tris]; area2 = (a2[:,1,0]-a2[:,0,0])*(a2[:,2,1]-a2[:,0,1]) - (a2[:,2,0]-a2[:,0,0])*(a2[:,1,1]-a2[:,0,1])
rel = np.sign(area2) * side
rest2d = rest2d.copy()
for name in np.unique(pid):
    m = tri_panel == name
    r = np.sign(np.median(rel[m]))
    verts = np.flatnonzero(pid == name)
    if r < 0: rest2d[verts, 0] *= -1; rel[m] *= -1; print("mirrored 2D panel", name)
a2 = rest2d[panel_tris]; area2 = (a2[:,1,0]-a2[:,0,0])*(a2[:,2,1]-a2[:,0,1]) - (a2[:,2,0]-a2[:,0,0])*(a2[:,1,1]-a2[:,0,1])
flip = np.zeros(len(side), bool)
for name in np.unique(pid):
    m = tri_panel == name; flip[m] = np.median(side[m]) < 0
    print("panel", name, "outward-sign fraction", float((side[m] > 0).mean()), "-> flip" if flip[m][0] else "")
wtris[flip] = wtris[flip][:, ::-1]; panel_tris[flip] = panel_tris[flip][:, ::-1]
a2 = rest2d[panel_tris]; area2 = (a2[:,1,0]-a2[:,0,0])*(a2[:,2,1]-a2[:,0,1]) - (a2[:,2,0]-a2[:,0,0])*(a2[:,1,1]-a2[:,0,1])
print("tris flipped:", int(flip.sum()), "of", len(flip), "| 2D area sign counts (+,-):", int((area2>0).sum()), int((area2<0).sum()))
if (area2 < 0).sum() and (area2 > 0).sum():   # unify: reflect whole 2D layout in y if mixed signs
    print("WARNING mixed 2D orientation")
elif (area2 < 0).all():
    rest2d[:, 1] *= -1; print("reflected all 2D y")
wp.config.quiet = True
wp.set_device("cpu")
builder = newton.ModelBuilder(up_axis=newton.Axis.Y)
newton.solvers.SolverStyle3D.register_custom_attributes(builder)
style3d.add_cloth_mesh(builder, pos=wp.vec3(0,0,0), rot=wp.quat_identity(), vel=wp.vec3(0,0,0),
    panel_verts=rest2d.tolist(), panel_indices=panel_tris.flatten().tolist(),
    vertices=wpos.tolist(), indices=wtris.flatten().tolist(), density=0.18, scale=1.0, particle_radius=0.006,
    tri_aniso_ke=wp.vec3(1.0e2, 1.0e2, 1.0e1), edge_aniso_ke=wp.vec3(2.0e-5, 1.0e-5, 5.0e-6))
builder.add_shape_mesh(body=-1, mesh=newton.Mesh(bv.astype(np.float32), bf.flatten().astype(np.int32)))
builder.add_ground_plane()
model = builder.finalize()
model.soft_contact_ke = 1.0e1; model.soft_contact_kd = 1.0e-5; model.soft_contact_mu = 0.3
model.set_gravity((0.0, -9.81, 0.0))
solver = newton.solvers.SolverStyle3D(model=model, config=newton.solvers.SolverStyle3D.Config(iterations=ITER))
s0, s1 = model.state(), model.state(); ctrl = model.control()
pipe = newton.CollisionPipeline(model); contacts = pipe.contacts()
fps, sub = 60, 10; dt = 1.0/fps/sub
body_m = trimesh.Trimesh(bv, bf, process=False)
def pen():
    p = s0.particle_q.numpy(); sd = trimesh.proximity.signed_distance(body_m, p); return p, float(sd.max()), int((sd>0).sum())
log=[]; t0=time.time()
for f in range(FRAMES):
    pipe.collide(s0, contacts)
    for _ in range(sub):
        s0.clear_forces(); solver.step(s0, s1, ctrl, contacts, dt); s0, s1 = s1, s0
    if f % 10 == 9 or f == FRAMES-1:
        p, md, ni = pen(); v = s0.particle_qd.numpy(); log.append(dict(frame=f+1, wall=time.time()-t0, max_pen=md, n_inside=ni, vmax=float(np.abs(v).max()), finite=bool(np.isfinite(p).all())))
        print(log[-1], flush=True)
wall = time.time()-t0
p = s0.particle_q.numpy()
out = A/"sim_style3d"; out.mkdir(exist_ok=True, parents=True)
np.savez_compressed(out/"result.npz", welded_positions=p.astype(np.float32), welded_tris=wtris.astype(np.int32), old2new=old2new.astype(np.int32), flip=flip)
json.dump(dict(frames=FRAMES, iterations=ITER, wall_s=wall, log=log, peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, particles=int(len(p)), tris=int(len(wtris))), open(out/"run.json","w"), indent=1)
print("done wall", round(wall,1), "peak rss MB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024))
