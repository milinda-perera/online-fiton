import numpy as np, warp as wp, newton
wp.config.quiet=True; wp.set_device("cpu")
b = newton.ModelBuilder(up_axis=newton.Axis.Y)
b.add_cloth_grid(pos=wp.vec3(0,1.5,0), rot=wp.quat_from_axis_angle(wp.vec3(1,0,0), -wp.pi/2), vel=wp.vec3(0,0,0), dim_x=30, dim_y=30, cell_x=0.02, cell_y=0.02, mass=0.18*0.0004,
                 tri_ke=1e3, tri_ka=1e3, tri_kd=1e1, edge_ke=1e-2, particle_radius=0.006, fix_left=True)
m = b.finalize(); m.set_gravity((0,-9.81,0))
sol = newton.solvers.SolverXPBD(m, iterations=10); s0,s1=m.state(),m.state(); c=m.control(); ct=m.contacts() if hasattr(m,"contacts") else None
pipe=newton.CollisionPipeline(m); ct=pipe.contacts()
for f in range(100):
    pipe.collide(s0,ct)
    for _ in range(10):
        s0.clear_forces(); sol.step(s0,s1,c,ct,1/600); s0,s1=s1,s0
    if f%25==24: print(f+1,"vmax",float(np.abs(s0.particle_qd.numpy()).max()),"ymin",float(s0.particle_q.numpy()[:,1].min()))
