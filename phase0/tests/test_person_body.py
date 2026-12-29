"""Bodies made from a person's measurements (AnnyAdapter.fit_person)."""
import pathlib, sys
import pytest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
S = lambda h, c, w, p, **k: dict(stature=h, chest_circumference=c, waist_circumference=w, hip_circumference=p, **k)
PEOPLE = {"female": (1, S(1.65, .90, .74, .98)), "female_curvy": (1, S(1.65, .95, .68, .98, underbust_circumference=.76)), "male": (0, S(1.70, .95, .82, .96)), "female_large": (1, S(1.70, 1.12, .98, 1.16)),
          "male_large": (0, S(1.85, 1.15, 1.05, 1.12, shoulder_width=.48)), "female_fuller": (1, S(1.62, 1.14, 1.00, 1.18)),
          "female_belly": (1, S(1.65, .90, .74, .98, belly_circumference=.87)), "female_belly_large": (1, S(1.62, 1.12, .98, 1.14, belly_circumference=1.10)), "male_belly": (0, S(1.75, 1.04, .98, 1.02, belly_circumference=1.05)), "female_flat": (1, S(1.68, .88, .70, .95, belly_circumference=.75)),
          "female_all": (1, S(1.65, .92, .74, .98, underbust_circumference=.78, shoulder_width=.38, upper_arm_circumference=.28, neck_circumference=.32, back_length=.41, arm_length=.56, wrist_circumference=.155, inseam=.75, thigh_circumference=.57, calf_circumference=.36)),
          "male_all": (0, S(1.80, 1.02, .88, 1.0, shoulder_width=.46, upper_arm_circumference=.33, neck_circumference=.39, back_length=.45, arm_length=.61, wrist_circumference=.175, inseam=.82, thigh_circumference=.58, calf_circumference=.38)), "female_small": (1, S(1.52, .80, .62, .86, upper_arm_circumference=.25, shoulder_width=.37))}
@pytest.mark.parametrize("who", PEOPLE)
def test_person(who):
    from vfp.anny_adapter import AnnyAdapter
    g, t = PEOPLE[who]; p, m, e, _ = AnnyAdapter().fit_person(t, g); assert max(abs(x) for x in e.values()) < 0.01, e
    if g: assert m["chest_circumference"]["value"] - m["underbust_circumference"]["value"] > 0.10 and p["cupsize"] > 0.45      # a real bust, not a wide back

def test_slices_match_trimesh():      # the fast slicer against the library one
    import numpy as np, trimesh
    from vfp import measure as M
    b = np.load(pathlib.Path(__file__).resolve().parents[2] / "phase1/out_female/_body/body/body_fitted.npz"); m = trimesh.Trimesh(b["vertices"], b["faces"], process=False)
    for y in np.linspace(.05, 1.6, 40):
        a = sorted(M._perimeter(p) for p in M._loops_at_height(m, y)); e = sorted(M._perimeter(np.asarray(p)) for p in m.section(plane_origin=[0, y, 0], plane_normal=[0, 1, 0]).discrete); assert np.allclose(a, e, atol=1e-6), y

def test_belly_is_its_own_measurement():      # same waist, bigger belly: only the belly grows, and the fit check sees it
    import numpy as np
    from vfp import fitcheck as FC, measure as M
    from vfp.anny_adapter import AnnyAdapter
    A = AnnyAdapter(); t = S(1.65, .90, .74, .98); (p, a, _, _), (q, b, _, _) = A.fit_person(t, 1), A.fit_person(dict(t, belly_circumference=.88), 1)
    assert b["belly_circumference"]["value"] - a["belly_circumference"]["value"] > .04 and all(abs(b[k]["value"] - a[k]["value"]) < .01 for k in t)
    lm = A.landmarks(q); assert abs(lm["navel"][1] - b["belly_circumference"]["level_m"]) < 1e-6 and b["hip_circumference"]["level_m"] < lm["navel"][1] < b["waist_circumference"]["level_m"]
