import time, numpy as np, torch, anny
model = anny.Anny().to(dtype=torch.float32)
ph = {k:0.5 for k in model.phenotype_labels}
t=time.time()
out = model(pose_parameters=torch.eye(4)[None,None].repeat(1,model.bone_count,1,1), phenotype_kwargs=ph)
print("fwd", time.time()-t)
v=out['rest_vertices'][0].numpy(); print("rest", v.shape, v.min(0), v.max(0))
v2=out['vertices'][0].numpy(); print("posed", v2.min(0), v2.max(0))
f=model.faces; print(type(f), getattr(f,'shape',None))
tf=model.get_triangular_faces() if callable(model.get_triangular_faces) else model.get_triangular_faces
print(getattr(tf,'shape',None))
print(model.config if hasattr(model,'config') else '')
print([b for b in model.bone_labels][:20])
