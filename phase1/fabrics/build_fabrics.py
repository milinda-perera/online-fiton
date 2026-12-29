"""Writes the fabric profiles that are based on published measurements. Run again after changing a number: python3 build_fabrics.py
Bending is given as labs report it (bending rigidity in uN.m, length and cross direction). Our cloth mesh is stiffer than its nominal value, by the factors in MESH:
energy of a sheet rolled on a cylinder over 1/2 * rigidity * curvature^2 * area, measured on the lattice of vfp/panels.py. phase1/tests/test_fabrics.py repeats that measurement."""
import json, pathlib
MESH = dict(cross=(.465, .322, 1.957), length=(.026, 2.890, .111))      # share of each solver value (cross, length, diagonal) in bending along each direction
SANAD = "Sanad 2013, PhD thesis, University of Leeds, etheses.whiterose.ac.uk/5046 (appendix A)"
EJTA = "EJTA vol 1 no 2, 2020, table 4 (circular bend, relative to cotton interlock)"
def solver_bending(length, cross):
    """Solver values (N.m) that make the mesh bend like the lab values; the cross and diagonal values are set equal."""
    (a, b, c), (p, q, r) = MESH["cross"], MESH["length"]; d = b * (p + r) - q * (a + c); x = (b * length - q * cross) / d; y = (length - (p + r) * x) / q
    assert x > 0 and y > 0; return [float(f"{v * 1e-6:.3g}") for v in (x, y, x)]
# name: label, g/m2, bending (length, cross), stretch limit or None, cut, what is measured, sources
F = dict(
    knit_jersey_light_v1=("Cotton jersey, light", 142, (3.0, 1.9), .25, "relaxed", "Weight: maker. Bending: estimated as 0.65 x a measured 197 g/m2 viscose interlock, the ratio measured between cotton jersey and cotton interlock.", [SANAD + " fabric K2", EJTA, "blankstyle.com spec sheet BC3001"]),
    knit_jersey_mid_v1=("Cotton jersey, medium", 180, (3.0, 1.9), .25, "relaxed", "As the light jersey, but heavier; its extra stiffness is not known, so it is not added.", [SANAD + " fabric K2", EJTA, "Stanley/Stella data sheet STDW144"]),
    knit_pique_v1=("Cotton pique (polo)", 220, (3.5, 2.2), .25, "relaxed", "Weight: maker. Bending: estimated as 0.76 x the measured interlock.", [SANAD + " fabric K2", EJTA, "sanmar.com spec sheet 54874"]),
    knit_fleece_v1=("Sweatshirt fleece", 350, (4.5, 2.9), .25, "relaxed", "Weight: maker. Bending: estimated as 0.98 x the measured interlock; probably too soft, because the fleece in that study may have been thinner.", [SANAD + " fabric K2", EJTA, "Stanley/Stella data sheet STSU178"]),
    knit_rib_elastane_v1=("Rib with elastane", 220, (9.2, 5.9), .5, "close", "Bending: estimated as 2.0 x the measured interlock (1x1 rib, 95/5 cotton/elastane). Weight and stretch limit are assumed.", [SANAD + " fabric K2", EJTA]),
    knit_compression_v1=("Sports compression knit", 173, (4.6, 2.9), .5, "close", "Weight: maker (87/13 polyester/spandex). Bending: that of the measured interlock, for lack of a measurement. Stretch limit assumed.", [SANAD + " fabric K2", "blankstyle.com spec sheet ST120LS"]),
    woven_viscose_v1=("Viscose, flowing", 108, (6.65, 3.60), None, None, "Weight, bending and shear measured on one plain viscose dress fabric.", [SANAD + " fabric W2"]),
    woven_linen_v1=("Linen", 185, (14.0, 7.6), None, None, "ESTIMATE: no measured linen was found. Between light cotton shirting and a measured 250 g/m2 plain cotton (34.3 and 18.7).", [SANAD + " fabric W5"]))
def profile(name, label, gsm, bend, limit, cut, note, sources):
    k = solver_bending(*bend); p = dict(schema_version="1.0", name=name, label=label, stretch=bool(limit))
    if limit: p.update(max_stretch=limit, fit=cut)
    p.update(calibration=dict(status="uncalibrated", method=None, note=note + " Stretch stiffness is limited by what the solver can hold, not measured. Not checked against a real garment."), sources=sources, areal_density_kg_m2=gsm / 1000, bending_rigidity_uNm=dict(length=bend[0], cross=bend[1]))
    base = json.loads((HERE / ("stretch_knit_v0.json" if limit else "woven_nonstretch_v2.json")).read_text())["solver_params"]; s = base["style3d"]; s["edge_aniso_ke"] = k
    if name == "woven_viscose_v1": s["tri_aniso_ke"][2] = 33.0      # measured shear rigidity, N/m
    return p | dict(solver_params=base)
HERE = pathlib.Path(__file__).resolve().parent
if __name__ == "__main__":
    for n, v in F.items(): (HERE / f"{n}.json").write_text(json.dumps(profile(n, *v), indent=1) + "\n"); print(n, solver_bending(*v[2]))
