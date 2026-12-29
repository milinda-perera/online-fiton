"""Which size to recommend, from the measurements of the person and of the garment alone (instant, nothing is simulated).

Room = garment girth minus body girth, compared at the same height. A place is "too small" when the cloth cannot go round it:
less than no room for normal fabric, more than the fabric can stretch for stretch fabric. Among the sizes that leave enough room
everywhere, the one whose chest is nearest to the usual room is recommended. The limits are ordinary cutting allowances, not measured comfort."""

# relaxed: garment against the middle of the body range the makers give for size M: +1% (BC3001), +10% (Gildan 85800), +14% (DT6065). close: -13% (ST120LS); -11% was chosen before that was known.
RULES = dict(woven=dict(usual=.13, enough=dict(Chest=.05, Waist=.04, Belly=.03, Hips=.03, Hem=.03, **{"Upper arm": .18}), least=0.0),
             stretch=dict(usual=-.11, enough=dict(Chest=-.18, Waist=-.18, Belly=-.18, Hips=-.18, Hem=-.18, **{"Upper arm": -.18}), least=None),
             # strap top: the chest is measured without the extra cloth in the cups; a boned top on sale is 68 cm in S and 84 cm in XL. Estimate, not a rule of the trade
             straps=dict(usual=-.19, enough={k: -.27 for k in ("Chest", "Waist", "Belly", "Hips", "Hem")}, least=None),
             relaxed=dict(usual=.08, enough=dict(Chest=-.02, Waist=-.02, Belly=-.02, Hips=-.02, Hem=-.02, **{"Upper arm": -.02}), least=None))

def _at(points, y):
    """Girth at height y on straight lines between known heights."""
    points = sorted(points)
    if y <= points[0][0]: return points[0][1]
    for (a, u), (b, v) in zip(points, points[1:]):
        if y <= b: return u + (v - u) * (y - a) / (b - a) if b > a else v
    return points[-1][1]

def room(garment, body):
    """{place: (garment cm, body cm)}. garment and body in cm; heights are measured down from the shoulder at the neck."""
    g, b = garment, body; c, L = g["chest"], g.get("length") or 65; tall = b.get("stature") or 170
    waist_y = b.get("back_length") or .245 * tall; belly_y, hip_y = waist_y + .03 * tall, waist_y + .115 * tall; under = min(g.get("armhole_depth") or 24, L - 5)
    line = [(under, c)] + [(y, g[k]) for k, y in (("waist", g.get("waist_height") or 43), ("hip", g.get("hip_height") or (g.get("waist_height") or 43) + 20)) if g.get(k) and under < y < L] + [(L, g.get("hem") or c)]
    out = {"Chest": (c, b["chest_circumference"])}; waist, hip = b.get("waist_circumference"), b.get("hip_circumference")
    if waist and L >= waist_y: out["Waist"] = (_at(line, waist_y), waist)
    belly = b.get("belly_circumference"); middle = [(waist_y, waist), (hip_y, hip)] + ([(belly_y, belly)] if belly else [])
    if belly and L >= belly_y: out["Belly"] = (_at(line, belly_y), belly)
    if waist and hip and L >= hip_y: out["Hips"] = (_at(line, hip_y), hip)
    elif waist and hip and L > waist_y + 3: out["Hem"] = (line[-1][1], _at(middle, L))
    sleeve = min((x for x in (g.get("upper_sleeve"), g.get("sleeve_opening") if (g.get("sleeve_length") or 20) < 30 else None) if x), default=None)
    if sleeve and b.get("upper_arm_circumference"): out["Upper arm"] = (sleeve, b["upper_arm_circumference"])
    return out

def advise(sizes, body, max_stretch=None, tried=None, relaxed=False, straps=False):
    """sizes: [(id, garment cm)]; tried: {id: status of a finished try-on}, which overrules the estimate: a size that could not be worn rules out every smaller one."""
    rule = RULES["woven" if not max_stretch else "straps" if straps else "relaxed" if relaxed else "stretch"]; failed = max((g.get("chest") or 0 for z, g in sizes if (tried or {}).get(z) == "does_not_fit"), default=0); least = 1 / (1 + max_stretch) - 1 if max_stretch else rule["least"]; out = {}; rank = {}
    for zid, g in sizes:
        if not g.get("chest") or not body.get("chest_circumference"): continue
        r = {k: (v[0] - v[1], v[0] / v[1] - 1) for k, v in room(g, body).items()}; tight = min(r, key=lambda k: r[k][1] - rule["enough"][k]); chest = r["Chest"][1] - rule["usual"]
        small = [k for k in r if r[k][1] < least]; snug = [k for k in r if k not in small and r[k][1] < rule["enough"][k]]
        fit = "too_small" if small or g["chest"] <= failed else "tight" if snug else "loose" if chest > .12 else "good"
        out[zid] = dict(fit=fit, places=small or snug, room_cm={k: round(v[0], 1) for k, v in r.items()})
        rank[zid] = (("good", "loose", "tight", "too_small").index(fit) if fit in ("tight", "too_small") else 0, abs(chest) if fit in ("good", "loose") else rule["enough"][tight] - r[tight][1])
    order = sorted(rank, key=rank.get); best = order[0] if order else None
    return dict(recommended=best if best and out[best]["fit"] != "too_small" else None, nearest=best, sizes=out)
