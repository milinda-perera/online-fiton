import time, json, numpy as np, torch, trimesh, anny, sys
torch.set_num_threads(4)
t=time.time()
model = anny.Anny().to(dtype=torch.float32)
print("load s", time.time()-t)
print("topology attrs:", [a for a in dir(model) if not a.startswith('_')][:80])
print("phenotype labels", model.phenotype_labels)
print("bone_count", model.bone_count)
ph = {k:0.5 for k in model.phenotype_labels}
t=time.time()
out = model(pose_parameters=torch.eye(4)[None,None].repeat(1,model.bone_count,1,1), phenotype_kwargs=ph)
print("fwd s", time.time()-t)
print(type(out), out.keys() if hasattr(out,'keys') else '')
