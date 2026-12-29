"""Gravity check: a 18 cm free strip of the fabric, held at one edge, must swing down within 1 s. Prints fraction of free length dropped.
Run with phase0/.venv-newton. usage: hang_check.py FABRIC.json"""
import json, sys, numpy as np, warp as wp, newton
from newton.solvers import style3d
wp.config.quiet = True; dev = "cuda:0" if wp.is_cuda_available() else "cpu"; wp.set_device(dev)
F = json.load(open(sys.argv[1])); P = F["solver_params"]["style3d"]; sub = P.get("substeps", 10)
n, m, h = 14, 6, 0.015
V = np.array([[i*h, j*h] for i in range(n) for j in range(m)])
T = np.array([t for i in range(n-1) for j in range(m-1) for a in [i*m+j] for t in ([a, a+m, a+1], [a+1, a+m, a+m+1])])
b = newton.ModelBuilder(up_axis=newton.Axis.Y); newton.solvers.SolverStyle3D.register_custom_attributes(b)
style3d.add_cloth_mesh(b, pos=wp.vec3(0,0,0), rot=wp.quat_identity(), vel=wp.vec3(0,0,0), panel_verts=V.tolist(), panel_indices=T.flatten().tolist(),
    vertices=np.c_[V[:,0], np.full(len(V), 2.0), V[:,1]].tolist(), indices=T.flatten().tolist(), density=F["areal_density_kg_m2"], scale=1.0, particle_radius=0.006,
    tri_aniso_ke=wp.vec3(*P["tri_aniso_ke"]), edge_aniso_ke=wp.vec3(*P["edge_aniso_ke"]))
for k in range(2*m): b.particle_mass[k] = 0.0; b.particle_flags[k] = int(b.particle_flags[k]) & ~int(newton.ParticleFlags.ACTIVE)
M = b.finalize(); M.set_gravity((0.0, -9.81, 0.0))
s = newton.solvers.SolverStyle3D(model=M, config=newton.solvers.SolverStyle3D.Config(iterations=P.get("iterations", 4))); s.collision = None
A, B, c, dt = M.state(), M.state(), M.control(), 1/60/sub
def frame():
    global A, B
    for _ in range(sub): A.clear_forces(); s.step(A, B, c, None, dt); A, B = B, A
if dev == "cpu":
    for _ in range(60): frame()
else:
    with wp.ScopedCapture() as cap: frame()
    for _ in range(60): wp.capture_launch(cap.graph)
print("DROP", float(2 - A.particle_q.numpy()[-m:, 1].mean()) / ((n-2)*h))
