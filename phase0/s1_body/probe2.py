import numpy as np, torch, anny
m = anny.Anny().to(dtype=torch.float32)
ph = {k:0.5 for k in m.phenotype_labels}
out = m(pose_parameters=torch.eye(4)[None,None].repeat(1,m.bone_count,1,1), phenotype_kwargs=ph)
h=out['rest_bone_heads'][0].numpy()
for i,l in enumerate(m.bone_labels):
    if any(k in l for k in ['root','head','neck','clavicle','upperarm01','lowerarm01','wrist','foot.L','spine']): print(i,l,np.round(h[i],3))
v=out['vertices'][0].numpy(); print(v.min(0),v.max(0))
import anny.anthropometry as A
an=A.Anthropometry(m); print({k:float(x) for k,x in an(out['rest_vertices']).__dict__.items()} if hasattr(an(out['rest_vertices']),'__dict__') else an(out['rest_vertices']))
