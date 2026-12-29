"""Cloth that trembles in one crease is finished; cloth that still travels is not."""
import os, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
def test_trembling_is_not_travelling(monkeypatch):
    d = next(p for p in sorted((ROOT / "phase1").glob("out_male*/size_*")) if (p / "garment/tshirt_M_mesh.npz").exists() and (p / "body/body_fitted.npz").exists())
    monkeypatch.setenv("VFP_ARTIFACTS", str(d)); monkeypatch.setattr(sys, "path", [str(ROOT / "phase0/s7_sim"), str(ROOT / "phase0"), *sys.path])
    for k in ("common", "metrics"): sys.modules.pop(k, None)
    import metrics as m
    still = np.full(4000, .0005); ok = lambda w, n=20: m.only_trembles(dict(wander_m=w, wander_frames=n))
    crease = still.copy(); crease[:15] = .009; far = still.copy(); far[0] = .02; drift = still.copy(); drift[:200] = .008; bad = still.copy(); bad[0] = np.nan
    assert ok(still) and ok(crease) and not ok(far) and not ok(drift) and not ok(bad) and not ok(crease, 5) and not m.only_trembles({})      # {}: results made before this check
    for k in ("common", "metrics"): sys.modules.pop(k, None)
