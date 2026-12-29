"""A pattern drafted from garment measurements has exactly those measurements, and its pieces fit together."""
import json, pathlib, sys
import numpy as np, pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from vfp import fitcheck as FC, panels as PN, tailor as T
TEE = dict(chest=1.10, length=.66, shoulder_width=.45, sleeve_length=.22, hem=1.12)
CASES = dict(tee=(TEE, 0), dress=(dict(chest=1.0, waist=.90, hip=1.12, length=.98, shoulder_width=.41, sleeve_length=.22, hem=1.3, neck_depth=.16, back_neck_depth=.05), 0), flare=(dict(TEE, waist=.95, hip=1.2, length=1.2, hem=2.6), 0),
             knit=(dict(chest=.86, waist=.72, hip=.92, length=.95, shoulder_width=.34, sleeve_length=.60, hem=.94, cuff=.18), 1), boxy=(dict(TEE, shoulder_width=.58, armhole_depth=.27, upper_sleeve=.46), 0), small=(dict(chest=.62, length=.45, shoulder_width=.27, sleeve_length=.18, hem=.62), 1))
@pytest.mark.parametrize("name", CASES)
def test_measurements_come_back(name, tmp_path):
    g, knit = CASES[name]; f = tmp_path / "p.json"; f.write_text(json.dumps(T.draft(g, bool(knit)))); R = PN.build_tshirt(f, h=.015); P = R["panels_json"]["panels"]; o, p = np.array(P["front"]["outline_m"]), P["front"]["points"]; sl = np.array(P["sleeve"]["outline_m"]); L = FC._edge_len
    row = lambda y: 4 * FC._half_width(o, y); got = dict(chest=4 * p["armhole"][0], length=o[:, 1].max(), shoulder_width=2 * p["shoulder"][0], hem=4 * p["hem"][0], sleeve_length=np.ptp(sl[:, 1]), waist=row(.43), hip=row(.63), neck_depth=p["cfNeck"][1], back_neck_depth=P["back"]["points"]["cbNeck"][1], cuff=np.ptp(sl[sl[:, 1] > sl[:, 1].max() - 1e-9][:, 0]), upper_sleeve=np.ptp([P["sleeve"]["points"][k][0] for k in ("bicepsLeft", "bicepsRight")]), armhole_depth=p["armhole"][1])
    for k, v in g.items(): assert abs(got[k] - v) < 1e-3, (k, got[k], v)
    E = R["edges"]
    for side, cap in (("front", "capFront"), ("back", "capBack")): assert abs(L(E[side]["armhole"]) - L(E[cap])) < 1e-3
    assert abs(L(E["front"]["side"]) - L(E["back"]["side"])) < 1e-6 and not any(R["meta"]["missing_boundary_edges"].values()) and not any(PN.triangle_quality(R[k][0], R[k][2])["degenerate"] for k in ("front", "back", "sleeve"))
def test_missing_measurement_is_named():
    with pytest.raises(T.Impossible, match="shoulder width"): T.draft({k: v for k, v in TEE.items() if k != "shoulder_width"})
def test_signed_distance_is_exact_where_cloth_can_be():
    """Side checked against the winding number (exact for a closed mesh), size against trimesh; neck down."""
    import trimesh; from vfp.distance import signed_distance
    b = np.load(pathlib.Path(__file__).resolve().parents[2] / "phase1/out_female/_body/body/body_fitted.npz"); m = trimesh.Trimesh(b["vertices"], b["faces"], process=False); T = m.triangles
    r = np.random.default_rng(3); v = b["vertices"]; v = v[v[:, 1] < .86 * v[:, 1].max()]; p = v[r.integers(0, len(v), 1500)] + r.normal(0, .02, (1500, 3))
    def inside(q):
        x = T - q; l = np.linalg.norm(x, axis=2); d = np.einsum("ij,ij->i", x[:, 0], np.cross(x[:, 1], x[:, 2])); e = l.prod(1) + sum((x[:, i] * x[:, j]).sum(1) * l[:, k] for i, j, k in ((0, 1, 2), (1, 2, 0), (2, 0, 1)))
        return np.arctan2(d, e).sum() / (2 * np.pi) > .5
    s = signed_distance(m, p); w = np.array([inside(q) for q in p]); assert ((s > 0) == w).all() and 200 < w.sum() < 1300
    assert np.allclose(abs(s), trimesh.proximity.closest_point(m, p)[1], atol=1e-9)
