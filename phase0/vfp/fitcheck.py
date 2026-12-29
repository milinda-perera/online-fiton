"""Pre-simulation geometric fit check (platform-owned, solver-independent).

For a NON-STRETCH fabric a garment cannot be worn if any of its closed circumferences is smaller than the body
circumference it has to go around.  This compares the flat pattern with the body before any simulation:

  ease = garment_circumference - body_circumference   (negative => the garment is physically too small)

Body tissue compressibility is ignored (unknown without calibration); the check is therefore slightly conservative.
"""
import numpy as np, trimesh
from shapely.geometry import Polygon, LineString
from . import measure as M


def _half_width(outline, y):
    """Width (m) of a half panel along the horizontal pattern row y (FreeSewing coords, y down)."""
    poly = Polygon(outline)
    if not poly.is_valid: poly = poly.buffer(0)
    minx, _, maxx, _ = poly.bounds
    inter = poly.intersection(LineString([(minx - 1, y), (maxx + 1, y)]))
    return float(inter.length) if not inter.is_empty else 0.0


def _edge_len(pts):
    return float(np.linalg.norm(np.diff(np.asarray(pts), axis=0), axis=1).sum())


def _arm_circumference(body, shoulder, elbow, dists):
    """Largest arm loop on planes perpendicular to the upper-arm axis at the given distances from the shoulder joint."""
    ax = (elbow - shoulder) / np.linalg.norm(elbow - shoulder); best = 0.0
    for d in dists:
        o = shoulder + d * ax; sec = body.section(plane_origin=o, plane_normal=ax)
        if sec is None: continue
        loops = [np.asarray(e) for e in sec.discrete if len(e) > 3]
        near = [l for l in loops if np.linalg.norm(l.mean(0) - o) < 0.06]   # the arm, not the torso
        if near:
            l = min(near, key=lambda l: np.linalg.norm(l.mean(0) - o)); best = max(best, _edge_len(l))
    return best


def check(R, body_v, body_f, landmarks, y_hps):
    """R: panels.build_tshirt() result (needs R['panels_json'] and R['edges']); returns a JSON-able dict."""
    P = R["panels_json"]["panels"]; fo, bo = np.array(P["front"]["outline_m"]), np.array(P["back"]["outline_m"])
    body = trimesh.Trimesh(body_v, body_f, process=False); H = body_v[:, 1].max()
    bm = M.measure(body_v, body_f, .54 if "navel" in landmarks else .57)      # the belly has its own row, so its underside must not count as hips
    underarm_p = P["front"]["points"]["armhole"][1]; hem_p = P["front"]["points"]["hem"][1]
    armpit_Y = M.armpit_level(body, 0.0, H)                    # body: where the arms join the torso
    chest_p = max(underarm_p + 0.01, y_hps - (armpit_Y - 0.01))  # never slice through the arms
    rows = {"chest (below underarm/armpit)": chest_p,
            "waist (body waist level)": y_hps - bm["waist_circumference"]["level_m"],
            **({"belly (body belly button level)": y_hps - landmarks["navel"][1]} if "navel" in landmarks else {}),      # the waist is the narrowest place, so it says nothing about a belly below it
            "hip (body hip level)": y_hps - bm["hip_circumference"]["level_m"],
            "hem (1 cm above garment hem)": hem_p - 0.01}
    checks = {}
    for name, yp in rows.items():
        Y = y_hps - yp
        if not (underarm_p <= yp <= hem_p):
            checks[name] = dict(applies=False, note="garment does not cover this level"); continue
        g = 2 * (_half_width(fo, yp) + _half_width(bo, yp))      # full front (2 halves) + full back (2 halves)
        b = M.circumference(body, Y, hull=name.startswith("hem"))      # just above the crotch the section dips between the legs; a hem spans that gap
        if not np.isfinite(b):
            checks[name] = dict(applies=False, level_m=float(Y), note="no single torso loop on the body at this level"); continue
        checks[name] = dict(applies=True, level_m=float(Y), garment_m=g, body_m=float(b), ease_m=g - float(b))
    # sleeve: straight-ish short sleeve -> its narrowest closed width must pass the arm's largest girth along the sleeve
    sl = np.array(P["sleeve"]["outline_m"]); spts = P["sleeve"]["points"]
    sleeve_w = min(spts["bicepsRight"][0] - spts["bicepsLeft"][0], spts["hemRight"][0] - spts["hemLeft"][0])
    for side in ("L", "R"):
        arm = _arm_circumference(body, np.array(landmarks["shoulder_" + side]), np.array(landmarks["elbow_" + side]), np.linspace(0.05, 0.15, 6))
        checks[f"upper arm {side} (sleeve opening vs arm girth)"] = (dict(applies=True, garment_m=float(sleeve_w), body_m=arm, ease_m=float(sleeve_w) - arm)
                                                                     if arm > 0 else dict(applies=False, note="arm girth not measurable"))
    # armhole: the armhole seam (front + back, one side) has to go around the arm where it joins the shoulder
    arm_hole = _edge_len(R["edges"]["front"]["armhole"]) + _edge_len(R["edges"]["back"]["armhole"])
    for side in ("L", "R"):
        scye = _arm_circumference(body, np.array(landmarks["shoulder_" + side]), np.array(landmarks["elbow_" + side]), np.linspace(0.02, 0.06, 5))
        checks[f"armhole {side} (armhole seam vs arm girth at shoulder)"] = (dict(applies=True, garment_m=arm_hole, body_m=scye, ease_m=arm_hole - scye)
                                                                              if scye > 0 else dict(applies=False, note="arm girth not measurable"))
    checks["armhole depth (garment underarm vs body armpit height)"] = dict(
        applies=True, garment_m=float(y_hps - underarm_p), body_m=float(armpit_Y), ease_m=float(armpit_Y - (y_hps - underarm_p)),
        note="negative = garment underarm sits above the body armpit (armhole too shallow)")
    # neck opening (dressing): pullover must pass over the head
    neck_open = 2 * (_edge_len(R["edges"]["front"]["neck"]) + _edge_len(R["edges"]["back"]["neck"]))
    ys = np.linspace(landmarks["head"][1], H - 0.02, 20)       # from the skull base up
    hs = [M.circumference(body, y, hull=True) for y in ys]   # tape-measure girth (convex hull), ignores ear/hair detail
    head = max([h for h in hs if np.isfinite(h)] or [float("nan")])
    neck = dict(garment_m=neck_open, body_m=float(head), ease_m=neck_open - float(head),
                note="dressing check: a pullover in non-stretch fabric needs an opening (placket/slit) if this is negative")
    fit_checks = {k: v for k, v in checks.items() if v.get("applies")}
    worst = min(fit_checks.items(), key=lambda kv: kv[1]["ease_m"]) if fit_checks else (None, None)
    return dict(method="flat-pattern circumference vs body circumference; tissue compression ignored",
                checks=checks, head_opening=neck, min_ease_m=worst[1]["ease_m"] if worst[1] else None,
                limiting=worst[0], fits=bool(worst[1] is None or worst[1]["ease_m"] >= 0.0),
                too_small=[dict(where=k, short_by_m=-v["ease_m"]) for k, v in fit_checks.items() if v["ease_m"] < 0])
