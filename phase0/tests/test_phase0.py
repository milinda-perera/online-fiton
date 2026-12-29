import json, pathlib, sys, numpy as np, pytest, trimesh
ROOT = pathlib.Path(__file__).resolve().parents[1]; A = ROOT / "artifacts"
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "s7_sim"))
from vfp import measure as M, panels as PN, contracts as C

def test_measure_cylinder_circumference_and_stature():
    r = 0.15
    cyl = trimesh.creation.cylinder(radius=r, height=1.7, sections=256, transform=trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0]))
    v = np.asarray(cyl.vertices).copy(); v[:, 1] -= v[:, 1].min()
    mesh = trimesh.Trimesh(v, cyl.faces, process=False)
    assert abs(M.circumference(mesh, 0.9) - 2 * np.pi * r) < 0.005
    assert abs((v[:, 1].max() - v[:, 1].min()) - 1.7) < 1e-9

def test_panels_triangulation_and_seams():
    R = PN.build_tshirt(A / "pattern/teagan_panels.json", h=0.025)
    assert all(n == 0 for n in R["meta"]["missing_boundary_edges"].values())
    for k in ("front", "back", "sleeve"):
        q = PN.triangle_quality(R[k][0], R[k][2]); assert q["min_angle_deg"] > 20 and q["degenerate"] == 0
    for s in R["seams_fb"]:
        assert len(s["pairs"]) >= 3 and all(a != b or s["a"] == s["b"] for a, b in s["pairs"])

def test_weld_union_find():
    from common import weld
    pos = np.array([[0, 0, 0], [1, 0, 0], [0, 0, 0.1], [1, 0, 0.1.__float__()]], float); tris = np.array([[0, 1, 2], [1, 3, 2]])
    wp_, wt, o2n = weld(pos, tris, [[(0, 2), (1, 3)]])
    assert len(wp_) == 2 and o2n[0] == o2n[2] and o2n[1] == o2n[3]
    assert np.allclose(wp_[o2n[0]], [0, 0, 0.05])

def test_body_asset_contract():
    m = json.load(open(A / "body/body_fitted.meta.json"))
    for k in ("schema_version", "model", "geometry", "measurements", "fit_quality", "landmarks_m"): assert k in m
    g = m["geometry"]; assert g["units"] == "m" and g["up_axis"] == "Y" and g["forward_axis"] == "+Z"
    assert C.sha256(A / "body" / g["uri"]) == g["sha256"]
    b = np.load(A / "body/body_fitted.npz"); v = b["vertices"]
    assert abs(v[:, 1].min()) < 1e-4 and 1.4 < v[:, 1].max() < 2.2          # feet on y=0, stature in metres
    toes = v[v[:, 1] < 0.03]; assert toes[:, 2].max() > abs(toes[:, 2].min())  # feet point to +Z

def test_garment_asset_contract():
    s = json.load(open(A / "garment/sewing.json")); assert s["units"] == "m" and s["schema_version"] == "1.0"
    assert C.sha256(A / "garment" / s["mesh_file"]) == s["mesh_sha256"]
    n = len(np.load(A / "garment" / s["mesh_file"])["positions"])
    for seam in s["seams"]:
        assert all(0 <= a < n and 0 <= b < n for a, b in seam["vertex_pairs"])

def test_sim_result_quality_gates():
    r = json.load(open(A / "phase0_sim_metrics.json"))["sim_style3d"]
    assert r["status"] == "OK" and r["finite"]
    assert r["penetration"]["n_vertices_inside"] == 0
    assert r["edge_strain_ratio"]["max"] < 1.2 and r["mesh"]["degenerate_tris"] == 0
    assert json.load(open(A / "phase0_sim_metrics.json"))["repeatability_style3d_A_vs_B"]["bitwise_identical"]

@pytest.mark.parametrize("gender,targets", [
    (0.0, {"stature": 1.82, "chest_circumference": 1.10, "waist_circumference": 1.02, "hip_circumference": 1.06}),  # was 4.4 cm off before the 2-stage fit
    (1.0, {"stature": 1.55, "chest_circumference": 1.05, "waist_circumference": 0.92, "hip_circumference": 1.16}),
])
def test_body_fit_within_1cm(gender, targets):
    from vfp.anny_adapter import AnnyAdapter
    ad = AnnyAdapter()
    p, m, e, _ = ad.fit_measurements(targets, init={"gender": gender})
    assert max(abs(x) for x in e.values()) < 0.01, e
    assert all(-1 <= v <= 1 for k, v in p.items() if k.startswith("local:"))
