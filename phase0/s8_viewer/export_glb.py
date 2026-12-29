import os, sys, json, pathlib, numpy as np, trimesh
from trimesh.visual.material import PBRMaterial
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); from vfp import contracts as C
from vfp.distance import signed_distance
A = pathlib.Path(os.environ.get("VFP_ARTIFACTS") or pathlib.Path(__file__).resolve().parents[1] / "artifacts"); out = A / "fitted"; out.mkdir(exist_ok=True)
b = np.load(A/"body/body_fitted.npz"); r = np.load(A/"sim_style3d/result.npz"); run = json.load(open(A/"sim_style3d/run.json"))
body = trimesh.Trimesh(r["body_vertices"] if "body_vertices" in r else b["vertices"], b["faces"], process=False)      # as the garment shaped it, if parts of it are soft
# render mesh: one Loop subdivision of the simulated cloth (display only; every metric uses the simulated mesh)
gv, gf = trimesh.remesh.subdivide_loop(r["welded_positions"].astype(float), r["welded_tris"], iterations=1)
sd = signed_distance(body, gv); near = np.flatnonzero(sd > -0.002)     # subdivision rounds corners: keep 2 mm off the skin
if len(near):
    cp, _, ti = trimesh.proximity.closest_point(body, gv[near]); gv[near] = cp + 0.002 * body.face_normals[ti]
gar = trimesh.Trimesh(gv, gf, process=False)
body.visual = trimesh.visual.TextureVisuals(material=PBRMaterial(name="body_skin", baseColorFactor=[0.80, 0.62, 0.52, 1.0], roughnessFactor=0.8, metallicFactor=0.0))
cloth = PBRMaterial(name="garment_navy", baseColorFactor=[0.09, 0.14, 0.24, 1.0], roughnessFactor=0.9, metallicFactor=0.0, doubleSided=True)
# One mesh per pattern panel, with UVs in METRES on the flat panel: glTF u = panel x + 0.5, v = panel y (down). Prints are placed with these.
g = np.load(A/"garment/tshirt_M_mesh.npz"); F, PT = r["welded_tris"], r["panel_tris"]; uv = g["rest2d"].astype(float)[PT]; pid = g["panel_ids"][PT[:, 0]]
a, b_, c = uv[:, 0], uv[:, 1], uv[:, 2]; ab, bc, ca = (a + b_) / 2, (b_ + c) / 2, (c + a) / 2
kids = gf.reshape(-1, 4, 3); assert len(kids) == len(F) and all((kids[:, k, k] == F[:, k]).all() for k in range(3)) and (kids[:, 0, 1] == kids[:, 1, 0]).all() and (kids[:, 0, 2] == kids[:, 2, 0]).all(), "unexpected subdivision order"
kuv = np.stack([np.stack(t, 1) for t in ((a, ab, ca), (ab, b_, bc), (ca, bc, c), (ab, bc, ca))], 1)      # corner UVs of the 4 children of every triangle
panels = {}
for name in dict.fromkeys(g["panel_ids"].tolist()):
    m = pid == name; fi = kids[m].reshape(-1); t = kuv[m].reshape(-1, 2)
    _, first, inv = np.unique(np.c_[fi, np.round(t * 1e6)], axis=0, return_index=True, return_inverse=True); vi = fi[first]
    # normals come from the whole garment, so shading stays smooth across seams (trimesh flips v on export)
    panels[name] = trimesh.Trimesh(gv[vi], inv.reshape(-1, 3), vertex_normals=gar.vertex_normals[vi], process=False,
                                   visual=trimesh.visual.TextureVisuals(uv=np.c_[t[first, 0] + 0.5, 1 - t[first, 1]], material=cloth))
# seams that shape a garment (cups) are drawn as a fine raised line; subdivided vertices of the simulated mesh keep their numbers
o2n = r["old2new"]; line = [gv[o2n[[p[0] for p in s["vertex_pairs"]]]] + .0008 * gar.vertex_normals[o2n[[p[0] for p in s["vertex_pairs"]]]] for s in json.load(open(A/"garment/sewing.json"))["seams"] if s["name"].startswith(("under_", "cup_"))]
if line:
    tube = trimesh.util.concatenate([trimesh.creation.cylinder(radius=.0009, segment=[p, q], sections=6) for l in line for p, q in zip(l[:-1], l[1:])]); tube.visual = trimesh.visual.TextureVisuals(uv=np.zeros((len(tube.vertices), 2)), material=PBRMaterial(name="seam", baseColorFactor=[.05, .05, .05, 1.0], roughnessFactor=0.9, metallicFactor=0.0)); panels["seamlines"] = tube
sc = trimesh.Scene(); sc.add_geometry(body, node_name="body", geom_name="body"); [sc.add_geometry(p, node_name="garment_" + n, geom_name="garment_" + n) for n, p in panels.items()]
sc.metadata.update(dict(schema_version=C.SCHEMA_VERSION, units="m", up_axis="Y", forward_axis="+Z", handedness="right",
    body_model="anny 0.6.2", pattern_source="freesewing/teagan 4.10.2", solver=f"newton style3d ({run.get('device', 'cpu')}) frames={run['frames']}",
    panel_uv="metres on the flat panel: u = x + 0.5, v = y down",
    note="Phase 0 feasibility artifact. Fabric parameters are uncalibrated placeholders; not a fit claim."))
f = out / "fit_phase0.glb"; sc.export(f, include_normals=True)   # smooth shading
C.write_json(out/"fit_phase0.manifest.json", dict(schema_version=C.SCHEMA_VERSION, file=f.name, sha256=C.sha256(f), bytes=f.stat().st_size, **C.COORD,
   inputs=dict(body_sha256=C.sha256(A/"body/body_fitted.npz"), garment_sha256=C.sha256(A/"garment/tshirt_M_mesh.npz"), sewing_sha256=C.sha256(A/"garment/sewing.json")),
   counts=dict(body_vertices=len(body.vertices), body_triangles=len(body.faces), garment_vertices=len(gar.vertices), garment_triangles=len(gar.faces))))
print("wrote", f, f.stat().st_size/1e6, "MB")
