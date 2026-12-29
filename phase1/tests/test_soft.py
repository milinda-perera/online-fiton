"""Soft breasts: who has them, which way they move, that volume is kept, and that nothing else on the body moves."""
import pathlib, sys
import numpy as np, pytest
ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "phase0"))
from vfp.soft import Soft, stiffness
def body(n): b = np.load(ROOT / "phase1" / n / "_body/body/body_fitted.npz"); return Soft(b["vertices"], b["faces"])
def pressed(s, pa, side=0.):
    s.load = -s.n * (s.A * pa * np.clip(s.n[:, 2], 0, 1))[:, None]; s.load[:, 0] -= side * s.side * s.A
    for _ in range(15): s.solve(.4)
    return s
def test_only_women_are_soft():
    for n, soft in (("out_female", True), ("sample_bodies/female_s", True), ("sample_bodies/female_l", True), ("out_male", False), ("sample_bodies/male_s", False), ("sample_bodies/male_l", False)): assert body(n).on == soft, n
def test_pressing_moves_tissue_without_losing_it():
    a, b = (pressed(body("out_female"), p) for p in (500, 2000)); x, y = a.report(), b.report(); assert 1 < x["max_pressed_in_mm"] < y["max_pressed_in_mm"] < 15 and x["max_pushed_out_mm"] > 0 and all(abs(v) < .5 for r in (x, y) for v in r["volume_change_pct"])
    rest = np.setdiff1d(np.arange(len(a.v0)), a.idx); assert np.array_equal(b.skin()[rest], b.v0[rest]) and stiffness(.4) > stiffness(.2) > stiffness(.01) > 500
def test_pressing_from_the_sides_brings_them_together_but_not_through_each_other():
    s = pressed(body("sample_bodies/female_l"), 0, 1000); g = s.report()["bust_points_apart_mm"]; assert g[1] < g[0] - 1
    s = pressed(body("sample_bodies/female_l"), 0, 60000); x = s.skin()[s.idx, 0] * s.side; assert (x > 0).all()
def test_cloth_away_from_the_body_does_nothing():
    s = body("out_female"); far = s.v0[s.idx] + [0, 0, .2]; s.press(far, np.tile([0, 0, -1.], (len(far), 1)), .1); assert not s.load.any()
    near = s.v0[s.idx] + .003 * s.n; s.press(near, .01 * s.n, .1); assert not s.load.any(); s.press(near, -.01 * s.n, .1); assert s.load[:, 2].sum() < 0      # cloth cannot pull skin outwards
