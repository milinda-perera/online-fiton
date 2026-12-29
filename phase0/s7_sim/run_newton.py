"""Run one Newton cloth solver (style3d | xpbd | vbd) on the Phase-0 garment+body, CPU only.
usage: run_newton.py SOLVER FRAMES ITERS OUTNAME"""
import sys, os, time, json, pathlib, resource, collections, numpy as np
if os.environ.get("VFP_DIE_WITH_PARENT"): import ctypes; ctypes.CDLL(None).prctl(1, 9)      # Linux: a simulation whose worker is gone would only waste time and write into the folder of the next one
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import warp as wp, newton
from newton.solvers import style3d
from common import *
SOLVER, FRAMES, ITER, OUTN = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
FAB = json.load(open(os.environ["VFP_FABRIC"])) if os.environ.get("VFP_FABRIC") else {"areal_density_kg_m2": 0.18, "solver_params": {"style3d": {"tri_aniso_ke": [100.0, 100.0, 10.0], "edge_aniso_ke": [2e-5, 1e-5, 5e-6]}}}
if os.environ.get("VFP_STAGE") == "fit":     # fit stage: the profile's own overrides, no dressing force
    _p = FAB["solver_params"]["style3d"]; _f = _p["fit_stage"]
    _p.update(tri_aniso_ke=_f["tri_aniso_ke"], edge_aniso_ke=_f["edge_aniso_ke"], dressing=[0, 0, 0]); _p["contact"] = dict(_p.get("contact", {}), mu=_f["mu"])
bv, bf, g, sew = load_inputs(); P = prepare(g, sew)
wp.config.quiet = True; DEVICE = os.environ.get("VFP_DEVICE", "cpu"); wp.set_device(DEVICE)   # CPU is the product default; cuda:0 is opt-in for development
builder = newton.ModelBuilder(up_axis=newton.Axis.Y)
fps, sub = 60, int(os.environ.get("SUBSTEPS", FAB["solver_params"]["style3d"].get("substeps", 10)))
if SOLVER == "style3d":
    newton.solvers.SolverStyle3D.register_custom_attributes(builder)
    style3d.add_cloth_mesh(builder, pos=wp.vec3(0,0,0), rot=wp.quat_identity(), vel=wp.vec3(0,0,0),
        panel_verts=P["rest2d"].tolist(), panel_indices=P["panel_tris"].flatten().tolist(),
        vertices=P["wpos"].tolist(), indices=P["wtris"].flatten().tolist(), density=FAB["areal_density_kg_m2"], scale=1.0, particle_radius=float(os.environ.get("PRAD", 0.006)),
        tri_aniso_ke=wp.vec3(*FAB["solver_params"]["style3d"]["tri_aniso_ke"]), edge_aniso_ke=wp.vec3(*FAB["solver_params"]["style3d"]["edge_aniso_ke"]))
    fc = FAB["solver_params"]["style3d"].get("contact", {})      # contact may be tuned per fabric (stiff fabric needs stiff contact)
    ckw = dict(ke=float(os.environ.get("CKE", fc.get("ke", 1e2))), kd=float(os.environ.get("CKD", fc.get("kd", 1e-2))), mu=float(os.environ.get("CMU", fc.get("mu", 0.3))))
else:
    import os
    ke, ka, kd = (float(os.environ.get("KE", 3e2)), float(os.environ.get("KA", 3e2)), float(os.environ.get("KD", 1.0))) if SOLVER == "xpbd" else (float(os.environ.get("KE", 1e3)), float(os.environ.get("KA", 1e3)), float(os.environ.get("KD", 1e-4)))
    builder.add_cloth_mesh(pos=wp.vec3(0,0,0), rot=wp.quat_identity(), scale=1.0, vel=wp.vec3(0,0,0),
        vertices=[wp.vec3(*p) for p in P["wpos"]], indices=P["wtris"].flatten().tolist(), density=0.18,
        tri_ke=ke, tri_ka=ka, tri_kd=kd, edge_ke=float(os.environ.get("EKE", 1e-1 if SOLVER == "xpbd" else 1e-2)), edge_kd=float(os.environ.get("EKD", 0.0)), particle_radius=0.006)
    # replace rest data by the 2D panel rest shapes (same as Style3D uses)
    poses, areas = [], []
    for t in P["panel_tris"]:
        a, b, c = P["rest2d"][t]; D = np.array([[b[0]-a[0], c[0]-a[0]], [b[1]-a[1], c[1]-a[1]]])
        areas.append(abs(np.linalg.det(D)) / 2); poses.append(np.linalg.inv(D).tolist())
    assert len(poses) == len(builder.tri_poses), (len(poses), len(builder.tri_poses))
    if not os.environ.get("NOREST"): builder.tri_poses[:] = poses; builder.tri_areas[:] = areas
    builder.edge_rest_angle[:] = [0.0] * len(builder.edge_rest_angle)
    ckw = dict(ke=float(os.environ.get("CKE", 1e2)), kd=float(os.environ.get("CKD", 1e0 if SOLVER == "xpbd" else 1e2)), mu=0.3)
if SOLVER == "vbd": builder.color()
skin = newton.Mesh(bv.astype(np.float32), bf.flatten().astype(np.int32))
if not os.environ.get("NOBODY"): builder.add_shape_mesh(body=-1, mesh=skin)
builder.add_ground_plane()
model = builder.finalize()
model.soft_contact_ke, model.soft_contact_kd, model.soft_contact_mu = ckw["ke"], ckw["kd"], ckw["mu"]
model.set_gravity((0.0, -9.81, 0.0))
if SOLVER == "style3d": solver = newton.solvers.SolverStyle3D(model=model, config=newton.solvers.SolverStyle3D.Config(iterations=ITER))
elif SOLVER == "xpbd": solver = newton.solvers.SolverXPBD(model, iterations=ITER)
else: solver = newton.solvers.SolverVBD(model, iterations=ITER)
s0, s1 = model.state(), model.state(); ctrl = model.control()
INIT = os.environ.get("VFP_INIT", "")      # continue from an earlier run of the same garment (e.g. drape stage after fit stage), at rest
if INIT:
    boss = os.getppid()                      # may be started early, while the stage before is still running: everything above is ready by then
    while not (A / INIT / "result.npz").exists():
        if os.getppid() != boss: sys.exit("the program that started this one is gone")
        time.sleep(0.02)
    q0 = np.load(A / INIT / "result.npz")["welded_positions"]; assert q0.shape == (model.particle_count, 3), "VFP_INIT is a different garment mesh"
    for st in (s0, s1): st.particle_q.assign(q0.astype(np.float32)); st.particle_qd.zero_()
pipe = newton.CollisionPipeline(model, soft_contact_gap=float(os.environ.get("CGAP", 0.01))); contacts = pipe.contacts()
COLLIDE_EACH_SUBSTEP = os.environ.get("VFP_COLLIDE_SUBSTEP", "1") == "1"   # default on: 18/24 -> 22/24 on the tight-garment bench
dt = 1.0 / fps / sub
# ---- shrink-to-fit ("start loose"): rest shape starts at START x true size, holds, then ramps linearly to 1.0.
# Uniform rest scaling leaves Style3D's precomputed PD matrix unchanged (area*s^2 times pose/s squared cancel), so only
# the tri_poses / tri_areas arrays read by the stretch kernel are rewritten, in place, between frames (graph-safe).
SH = [float(x) for x in os.environ.get("VFP_SHRINK", "1.0,0,0").split(",")]   # start_scale, hold_until_frame, ramp_end_frame
@wp.kernel
def _scale_rest(p0: wp.array(dtype=wp.mat22), a0: wp.array(dtype=float), s: float, p: wp.array(dtype=wp.mat22), a: wp.array(dtype=float)):
    i = wp.tid(); p[i] = p0[i] * (1.0 / s); a[i] = a0[i] * s * s
pose0, area0 = wp.clone(model.tri_poses), wp.clone(model.tri_areas)
def rest_scale(f):
    s0_, hold, end = SH
    if s0_ == 1.0 or f >= end: return 1.0
    if f <= hold: return s0_
    return s0_ + (1.0 - s0_) * (f - hold) / (end - hold)
cur_scale = [None]
def apply_scale(f):
    sc = rest_scale(f)
    if sc != cur_scale[0]:
        wp.launch(_scale_rest, dim=len(area0), inputs=[pose0, area0, sc], outputs=[model.tri_poses, model.tri_areas], device=DEVICE)
        cur_scale[0] = sc
if SOLVER != "style3d" and SH[0] != 1.0: raise SystemExit("VFP_SHRINK is only implemented for style3d")
# ---- dressing phase: the start pose is compressed and springs out into a round tube that nothing pulls back in. Press the torso
# panels horizontally toward the body axis (ramped up, then down to exactly zero) so slack falls into folds; the rest is gravity only.
DR = [float(x) for x in os.environ.get("VFP_DRESS", ",".join(map(str, FAB["solver_params"]["style3d"].get("dressing", [0, 0, 0])))).split(",")]      # strength in g, start_frame, end_frame
torso = np.zeros(len(P["wpos"]), np.float32); pids = g["panel_ids"]; torso[P["old2new"][(pids == "front") | (pids == "back")]] = 1.0
torso[P["old2new"][(pids == "sleeve_L") | (pids == "sleeve_R")]] = 0.0
ylo, yhi = P["wpos"][:, 1].min(), P["wpos"][:, 1].max(); tz = bv[(bv[:, 1] > ylo) & (bv[:, 1] < yhi) & (np.abs(bv[:, 0]) < 0.12)]
axis_z = float((tz[:, 2].max() + tz[:, 2].min()) / 2)
dress_w = wp.array(torso, dtype=float); dress_s = wp.zeros(1, dtype=float)
@wp.kernel
def _dress(q: wp.array(dtype=wp.vec3), m: wp.array(dtype=float), w: wp.array(dtype=float), s: wp.array(dtype=float), zc: float, f: wp.array(dtype=wp.vec3)):
    i = wp.tid(); d = wp.vec3(-q[i][0], 0.0, zc - q[i][2]); f[i] = f[i] + wp.normalize(d) * (9.81 * s[0] * w[i] * m[i])
def dress(f):
    k, a, b = DR
    dress_s.fill_(float(k * np.sin(np.pi * (f - a) / (b - a))) if k and a < f < b else 0.0)
# ---- stop when settled (fit stage only): "over" is the share of cloth stretched beyond 3%, which decides whether the garment can be worn.
# Stop once the cloth moves < 1.5 mm in 10 frames and "over" is steady, twice in a row. Near the 1% limit the garment always gets all frames.
SETTLE = os.environ.get("VFP_STAGE") == "fit" and os.environ.get("VFP_SETTLE", "1") == "1"
_w = P["rest2d"][P["panel_tris"]]; _d = np.stack([_w[:, 1] - _w[:, 0], _w[:, 2] - _w[:, 0]], 2); rest_inv, rest_area = np.linalg.inv(_d), np.abs(np.linalg.det(_d)) / 2
def share_over(p):
    q = p[P["wtris"]].astype(float); F = np.stack([q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]], 2) @ rest_inv; return float(rest_area[np.linalg.svd(F, compute_uv=False)[:, 0] > 1.03].sum() / rest_area.sum())
def settled(p, last, calm):
    """last: (positions, share) 10 frames ago. Returns the new last and how many checks in a row were calm."""
    now = (p, share_over(p)); ok = last is not None and np.isfinite(p).all() and np.percentile(np.linalg.norm(p - last[0], axis=1), 99) < 0.0015 and abs(now[1] - last[1]) < 0.0005 and not 0.007 < now[1] < 0.014
    return now, calm + 1 if ok else 0
last, calm = None, 0
recent = collections.deque(maxlen=20)      # positions in the last third of a second: metrics.py tells cloth that still travels from a crease that only trembles
# ---- soft breasts (close-fitting cloth on a woman, last stage): every few frames the skin gives way to the pull of the cloth, see vfp/soft.py
SOFT_FROM, SOFT_EVERY, SOFT_UNTIL, soft = 40, 5, FRAMES - 25, None      # the cloth first has to lie on the body, and at the end the body has to keep still
if SOLVER == "style3d" and os.environ.get("VFP_SOFT") == "1" and os.environ.get("VFP_STAGE") != "fit":
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); from vfp.soft import Soft
    soft = Soft(bv, bf); soft = soft if soft.on else None
_ke = np.array(FAB["solver_params"]["style3d"]["tri_aniso_ke"], float); _mass = model.particle_mass.numpy().astype(float)
def cloth_pull(p):
    """Force (N) of the stretched cloth and its weight on every particle: the same energy as Style3D's eval_stretch_kernel."""
    q = p[P["wtris"]].astype(float); F = np.stack([q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]], 2) @ rest_inv; l = np.maximum(np.linalg.norm(F, axis=1), 1e-9); d = F / l[:, None]; dot = (d[:, :, 0] * d[:, :, 1]).sum(1)[:, None]
    H = np.stack([_ke[0] * (l[:, :1] - 1) * d[:, :, 0] + _ke[2] * dot * d[:, :, 1], _ke[1] * (l[:, 1:] - 1) * d[:, :, 1] + _ke[2] * dot * d[:, :, 0]], 2) * rest_area[:, None, None] @ rest_inv.transpose(0, 2, 1)
    f = np.zeros((len(p), 3)); np.add.at(f, P["wtris"][:, 0], H[:, :, 0] + H[:, :, 1]); np.add.at(f, P["wtris"][:, 1], -H[:, :, 0]); np.add.at(f, P["wtris"][:, 2], -H[:, :, 1]); f[:, 1] -= 9.81 * _mass; return f
def give_way():
    p = s0.particle_q.numpy(); soft.press(p.astype(float), cloth_pull(p), ckw["mu"]); skin.mesh.points.assign(soft.solve(.35).astype(np.float32)); skin.mesh.refit()
log = []; t0 = time.time(); cpu0 = time.process_time()
def simulate_frame():
    global s0, s1
    if not COLLIDE_EACH_SUBSTEP: pipe.collide(s0, contacts)
    for _ in range(sub):
        if COLLIDE_EACH_SUBSTEP: pipe.collide(s0, contacts)   # re-detect contacts every substep (prevents tunnelling)
        s0.clear_forces()
        if DR[0]: wp.launch(_dress, dim=len(torso), inputs=[s0.particle_q, model.particle_mass, dress_w, dress_s, axis_z], outputs=[s0.particle_f])
        solver.step(s0, s1, ctrl, contacts, dt); s0, s1 = s1, s0
USE_GRAPH = DEVICE.startswith("cuda") and sub % 2 == 0 and os.environ.get("VFP_GRAPH", "1") == "1"
def record():                              # record one frame (does not advance it)
    with wp.ScopedCapture() as cap: simulate_frame()
    return cap.graph
graph = None
if USE_GRAPH:
    apply_scale(0); simulate_frame()       # warm-up: compiles kernels, allocates buffers (counts as frame 1)
    graph = record()
for f in range(1 if graph else 0, FRAMES):
    apply_scale(f); dress(f)
    if graph: wp.capture_launch(graph)
    else: simulate_frame()
    if soft and SOFT_FROM <= f <= SOFT_UNTIL and f % SOFT_EVERY == 0: give_way()
    if SETTLE and f % 10 == 9 and f >= 49: last, calm = settled(s0.particle_q.numpy(), last, calm)
    if SETTLE and f >= 30 or f >= FRAMES - 20: recent.append(s0.particle_q.numpy())
    done = calm >= 2 or f == FRAMES - 1
    if done or f % (20 if graph else 5) == (19 if graph else 4): (A / f"{OUTN}.progress").write_text(f"{1 if done else (f + 1) / FRAMES:.3f}")      # read by the site's progress bar; on the card only where the loop waits for it anyway
    if f % 20 == 19 or done:
        p = s0.particle_q.numpy(); v = s0.particle_qd.numpy()
        log.append(dict(frame=f+1, wall=round(time.time()-t0, 2), vmax=float(np.abs(v).max()), finite=bool(np.isfinite(p).all())))
        print(log[-1], flush=True)
        if done or not np.isfinite(p).all(): break
wall = time.time() - t0
p = s0.particle_q.numpy()
h = np.array(recent); wander = np.linalg.norm(h - h.mean(0), axis=2).max(0)      # how far each point got from its average place
out = A / OUTN; out.mkdir(exist_ok=True, parents=True)
np.savez_compressed(out/"part.npz", welded_positions=p.astype(np.float32), welded_velocities=s0.particle_qd.numpy().astype(np.float32), wander_m=wander.astype(np.float32), wander_frames=len(h), **(dict(body_vertices=soft.skin()) if soft else {}), welded_tris=P["wtris"].astype(np.int32), panel_tris=P["panel_tris"].astype(np.int32),
                    rest2d=P["rest2d"].astype(np.float32), old2new=P["old2new"].astype(np.int32))
os.replace(out/"part.npz", out/"result.npz")       # complete before anyone waiting can see it
json.dump(dict(solver=SOLVER, frames=log[-1]["frame"], iterations=ITER, substeps=sub, fps=fps, wall_s=wall, cpu_s=time.process_time()-cpu0, log=log,
               peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024, particles=int(len(p)), tris=int(len(P["wtris"])),
               newton=__import__("importlib.metadata", fromlist=["x"]).version("newton"), warp=wp.__version__, soft_contact=ckw, fabric=FAB.get("name"), soft_body=soft and soft.report(), device=DEVICE, shrink_schedule=SH, dressing_phase=DR, init=INIT, collide_each_substep=COLLIDE_EACH_SUBSTEP, contact_gap=pipe.soft_contact_gap), open(out/"run.json","w"), indent=1)
print("done", SOLVER, "wall", round(wall,1), "cpu", round(time.process_time()-cpu0,1), "rss MB", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024))
