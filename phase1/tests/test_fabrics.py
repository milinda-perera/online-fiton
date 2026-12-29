"""Fabric profiles from published measurements: the lab bending values really reach the cloth, and files match the script that makes them."""
import json, pathlib, subprocess, sys
import jsonschema, pytest
R = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(R / "phase1/fabrics"), str(R / "phase0")]
import build_fabrics as B
from vfp import strappy as ST, tailor as T
CHECK = r'''
import json, sys, numpy as np
from newton._src.solvers.style3d.cloth import _compute_edge_bending_data as D
from scipy.spatial import Delaunay
h = .015; p = np.array([(x + (h / 2 if r % 2 else 0), r * h * 3 ** .5 / 2) for r in range(47) for x in np.arange(0, .6, h)]); t = Delaunay(p).simplices
area = lambda t: (p[t][:, 1, 0] - p[t][:, 0, 0]) * (p[t][:, 2, 1] - p[t][:, 0, 1]) - (p[t][:, 1, 1] - p[t][:, 0, 1]) * (p[t][:, 2, 0] - p[t][:, 0, 0])
t = t[abs(area(t)) > 1e-6]; m = area(t) < 0; t[m] = t[m][:, ::-1]; out = {}
for name, ke in json.load(sys.stdin).items():
    e, k, A, c, _ = D(p, t, t, tuple(ke)); e, k, A, c = map(np.array, (e, k, A, c)); ok = (e >= 0).all(1); e, k, A, c = e[ok], k[ok], A[ok], c[ok]; out[name] = []
    w = np.stack([-c[:, 0] - c[:, 2], -c[:, 1] - c[:, 3], c[:, 2] + c[:, 3], c[:, 0] + c[:, 1]], 1)
    for axis in (1, 0):      # rolled along its length, then across
        q = np.c_[p, np.zeros(len(p))]; q[:, axis] = .1 * np.sin(p[:, axis] / .1); q[:, 2] = .1 * np.cos(p[:, axis] / .1)
        out[name].append(float((k * 3 / A * (np.einsum("ij,ijk->ik", w, q[e]) ** 2).sum(1)).sum() / 2 / (50 * area(t).sum() / 2) * 1e6))
print(json.dumps(out))'''
def test_files_are_current_and_valid():
    s = json.load(open(R / "contracts/json-schema/fabric_profile.schema.json"))
    for n, v in B.F.items(): d = json.load(open(R / f"phase1/fabrics/{n}.json")); jsonschema.validate(d, s); assert d == json.loads(json.dumps(B.profile(n, *v))) and d["calibration"]["status"] == "uncalibrated" and d["sources"]
def test_cloth_bends_like_the_lab_value():
    ke = {n: json.load(open(R / f"phase1/fabrics/{n}.json"))["solver_params"]["style3d"]["edge_aniso_ke"] for n in B.F}
    o = subprocess.run([str(R / "phase0/.venv-newton/bin/python"), "-c", CHECK], input=json.dumps(ke), capture_output=True, text=True); assert o.returncode == 0, o.stderr[-800:]
    for n, got in json.loads(o.stdout).items(): assert got == pytest.approx(B.F[n][2], rel=.05), n
def test_designs_can_be_sewn():
    D = json.load(open(R / "phase1/designs/designs.json"))["designs"]; assert len({d["key"] for d in D}) == 11
    for d in D:
        f = json.load(open(R / f"phase1/fabrics/{d['fabric']}.json")); assert d["source"] and d["published"]
        for z, g in d["sizes"].items():
            m = {k: v / 100 for k, v in g.items()}; q = ST.draft(m) if d["sleeve"] == "straps" else T.draft(m, "max_stretch" in f, f.get("fit") == "relaxed"); assert all(abs(q["finished_m"][k] * 100 - v) < 1e-6 for k, v in g.items()), (d["key"], z); assert q["cut"] == ("strappy" if d["sleeve"] == "straps" else "fitted" if f["stretch"] else "tailored")
def test_relaxed_knit_has_room_and_long_sleeves():
    g = dict(chest=1.18, length=.74, shoulder_width=.53, sleeve_length=.665, hem=1.06); a, b = T.draft(g, True, True)["finished_m"], T.draft(g, True)["finished_m"]; assert a["upper_sleeve"] == pytest.approx(T.defaults(g, False)["upper_sleeve"]) != b["upper_sleeve"]
    with pytest.raises(T.Impossible, match="need the stretch fabric"): T.draft(g, False)
