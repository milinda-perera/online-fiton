"""Accounts, the two roles, a customer's private body, try-on with result reuse, deletion."""
import pathlib, subprocess, sys, os, time
import pytest
from fastapi.testclient import TestClient
from test_api import A, M, P, c, check, db, fake_body, fake_fit, product, shop, worker      # c is the client fixture
BODY = dict(build="female", body_cm=P, consent=True); PW = "correct horse"; SH = "/v1/shopping"
def account(role="customer", **k):      # its own client, so its own login cookie
    q = TestClient(A.app); r = q.post("/v1/auth/signup", json=dict(dict(email=f"{db.uid()}@Example.com", password=PW, role=role, **({"shop_name": "S"} if role == "creator" else {})), **k)); assert r.status_code == 201, r.text; q.email = r.json()["email"]; return q
def selling(c, h, sizes=("M",)):
    p = product(c, h, sizes); u = f"/v1/products/{p['id']}"; c.post(u + "/variants", json=dict(name="Navy", colour="#17233d"), headers=h); check(c, h, p)
    p = c.post(u + "/publish", headers=h).json(); assert p["status"] == "published"; return p
def tenant(q):
    with db.Session() as s: return s.scalar(A.select(db.User).where(db.User.email == q.email)).tenant_id
def body_of(q): r = q.post(SH + "/body", json=BODY); assert r.status_code == 201, r.text; worker.main(once=True); return r.json()["id"]
@pytest.fixture
def fakes(monkeypatch): seen = []; monkeypatch.setattr(worker, "make_body", fake_body); monkeypatch.setattr(worker, "fit_one", fake_fit(seen)); return seen

def one(p): return dict(size_id=p["sizes"][0]["id"])
def test_accounts(c):
    q = account("creator", shop_name="Anna"); assert q.get("/v1/auth/me").json() == dict(email=q.email, role="creator", shop="Anna") and q.email == q.email.lower()
    ck = [k for k in q.cookies.jar if k.name == "vfp_login"][0]; assert ck.has_nonstandard_attr("HttpOnly")
    up = lambda **k: c.post("/v1/auth/signup", json=dict(dict(email="x@y.zz", password=PW, role="creator", shop_name="S"), **k)).status_code
    assert up(email=q.email.upper()) == 409 and up(password="short") == 422 and up(role="admin") == 422 and up(email="nope") == 422 and up(shop_name=" ") == 422
    n = TestClient(A.app); li = lambda **k: n.post("/v1/auth/login", json=dict(dict(email=q.email, password=PW), **k)).status_code
    assert li(password="wrong password") == 401 and li(email="nobody@y.zz") == 401 and n.get("/v1/shop").status_code == 401 and li() == 200 and n.get("/v1/shop").json()["name"] == "Anna"
    old = n.cookies["vfp_login"]; n.post("/v1/auth/logout"); assert c.get("/v1/auth/me", headers={"Cookie": f"vfp_login={old}"}).status_code == 401
    for _ in range(10): li(password="wrong password")
    assert li() == 429      # guessing is stopped
    with db.Session() as s: assert PW not in str([(u.password_hash, u.email) for u in s.scalars(A.select(db.User))])
    with db.Session() as s:
        for l in s.scalars(A.select(db.Login)): l.expires_at = "2020-01-01T00:00:00+00:00"
        s.commit()
    assert q.get("/v1/auth/me").status_code == 401
def test_old_shop_can_be_attached_once(c):
    sid, h = shop(c, "Old"); p = product(c, h); q = account("creator", shop_key=h["X-Shop-Key"]); assert [x["id"] for x in q.get("/v1/products").json()] == [p["id"]] and q.get("/v1/shop").json()["name"] == "Old"
    for k, code in ((h["X-Shop-Key"], 409), ("wrong", 422)): assert c.post("/v1/auth/signup", json=dict(email=f"{db.uid()}@a.bc", password=PW, role="creator", shop_key=k)).status_code == code
def test_roles_are_separate(c, fakes):
    cr, cu = account("creator"), account()
    for m, u in (("get", "/v1/shop"), ("get", "/v1/products"), ("post", "/v1/products"), ("get", "/v1/people"), ("delete", "/v1/shop")): assert cu.request(m, u, **(dict(json={}) if m == "post" else {})).status_code in (403, 422) and TestClient(A.app).request(m, u).status_code in (401, 422)
    assert cu.post("/v1/products", json=dict(title="x")).status_code == 403
    assert cr.post(SH + "/body", json=BODY).status_code == 403 and c.post(SH + "/body", json=BODY).status_code == 401
    assert cu.post("/v1/auth/logout", headers=dict(origin="http://evil.test")).status_code == 403 and cu.get("/v1/auth/me").status_code == 200      # another website cannot use the login
    assert cu.get("/v1/auth/me", headers=dict(origin="http://testserver")).status_code == 200
def test_creator_makes_tries_and_publishes(c, fakes):
    q = account("creator"); p = product(q, {}, ("S", "M")); u = f"/v1/products/{p['id']}"; q.post(u + "/variants", json=dict(name="Navy", colour="#17233d")); check(q, {}, p)
    assert q.post(u + "/preview", json=dict(person_id="female_l")).json()["person_id"] == "female_l"; worker.main("preview", once=True); assert {b for _, b in fakes} == {"female_l"}
    r = q.get(u).json(); assert r["last_preview"]["status"] == "completed" and list(r["sizes"][0]["fit"]) == ["female_l"]; v = q.get(u + "/preview/female_l/summary.json").json(); assert v["build"] == "female" and v["bodies"] == [dict(id="female_l", name="Female L")]
    assert q.post(u + "/preview", json=dict(person_id="female_xl")).status_code == 422
    q.post(u + "/preview"); worker.main("preview", once=True); assert {b for _, b in fakes} == {"female_l", "male", "female"}
    assert q.post(u + "/publish").json()["status"] == "published" and p["id"] in [x["id"] for x in c.get(SH + "/products").json()]
def test_all_sample_bodies_exist():
    import json
    for k, (_, build) in db.SAMPLES.items():
        r = json.loads(worker.BODIES[k].read_text()); assert (r["gender"] == 1) == (build == "female")
        d = A.ROOT / (f"phase1/out_{k}" if k in ("male", "female") else f"phase1/sample_bodies/{k}") / "_body"; m = json.loads((d / "body/body_fitted.meta.json").read_text()); assert m["fit_quality"]["max_abs_error_m"] < .01 and (d / "cache_key").exists(), k
def test_customer_flow_and_result_reuse(c, fakes):
    _, h = shop(c, "Shop"); p = selling(c, h, ("S", "M")); q = account(); f = f"{SH}/products/{p['id']}/fit"
    assert q.get(SH + "/body").status_code == 404 and q.post(f, json=one(p)).status_code == 404                                # body comes first
    for bad in (dict(BODY, consent=False), {k: v for k, v in BODY.items() if k != "consent"}, dict(BODY, body_cm=dict(P, stature=20))): assert q.post(SH + "/body", json=bad).status_code == 422
    assert q.post(SH + "/body", json=BODY).status_code == 201 and q.post(SH + "/body", json=BODY).status_code == 409 and q.post(f, json=one(p)).status_code == 409
    worker.main(once=True); me = q.get(SH + "/body").json(); assert me["status"] == "ready" and me["consent_at"] and me["fittings"] == []
    assert q.get(SH + "/body/view/size_body/body/body_fitted.glb").content == b"glTF" and q.get(SH + "/body/view/summary.json").json() == dict(sizes=dict(body={}), labels=dict(body="You"), build="female")
    assert q.post(f, json=one(p)).json()["status"] == "queued" and q.post(f, json=one(p)).status_code == 202; worker.main("preview", once=True); assert len(fakes) == 1      # asked twice, simulated once
    r = q.get(f).json(); assert r["status"] == "completed" and list(r["sizes"]) == [p["sizes"][0]["id"]]; q.post(f, json=one(p)); worker.main("preview", once=True); assert len(fakes) == 1
    assert len(q.get(SH + "/body").json()["fittings"]) == 1; z = p["sizes"][0]["id"]
    assert q.get(f"{f}/size_{z}/fitted/fit_phase0.glb").content == b"glTF" and q.get(f + "/summary.json").json()["build"] == "female"
    for bad in (f"size_{z}/secret.txt", "..%2f..%2fdev.db"): assert q.get(f"{f}/{bad}").status_code == 404
    _, h2 = shop(c, "Other shop"); p2 = selling(c, h2); assert q.post(f"{SH}/products/{p2['id']}/fit", json=one(p2)).status_code == 202; worker.main("preview", once=True); assert len(q.get(SH + "/body").json()["fittings"]) == 2      # one body, every shop
    assert {p["id"], p2["id"]} <= {x["id"] for x in q.get(SH + "/products").json()} and [x["id"] for x in q.get(f"{SH}/products?shop={p2['shop_id'] if 'shop_id' in p2 else _}").json()] == [p2["id"]]
    c.post(f"/v1/products/{p['id']}/unpublish", headers=h); assert q.get(f).status_code == 404
def test_nobody_else_sees_a_customer(c, fakes):
    _, h = shop(c); p = selling(c, h); u = f"/v1/products/{p['id']}"; f = f"{SH}/products/{p['id']}/fit"; q = account(); x = body_of(q); q.post(f, json=one(p)); worker.main("preview", once=True); z = p["sizes"][0]["id"]
    with db.Session() as s: j = s.scalar(A.select(db.Job).where(db.Job.person_id == x)).id
    for t in (c.get("/v1/people", headers=h), c.get(u, headers=h), c.get("/v1/products", headers=h), c.get(SH + "/products")): assert t.status_code == 200 and x not in t.text and q.email not in t.text
    for m, url in (("get", f"/v1/people/{x}/view/summary.json"), ("delete", f"/v1/people/{x}"), ("get", f"{u}/preview/{x}/summary.json"), ("get", f"{u}/preview/{x}/size_{z}/body/body_fitted.glb"), ("get", f"/v1/jobs/{j}")): assert c.request(m, url, headers=h).status_code == 404, url
    assert c.post(u + "/preview", json=dict(person_id=x), headers=h).status_code == 404
    o = account(); body_of(o); assert o.get(f).json()["sizes"] == {} and o.get(f + "/summary.json").status_code == 404
def test_deleting_body_or_account_leaves_nothing(c, fakes):
    _, h = shop(c); p = selling(c, h); q = account(); f = f"{SH}/products/{p['id']}/fit"; left = lambda x: list(db.STORAGE.rglob(f"*{x}*")); t = tenant(q)
    for how in ("body", "account"):
        x = body_of(q); q.post(f, json=one(p)); worker.main("preview", once=True); assert left(x)
        if how == "body": assert q.delete(SH + "/body").status_code == 204
        else: assert q.post("/v1/auth/delete-account", json=dict(password="wrong")).status_code == 401 and q.post("/v1/auth/delete-account", json=dict(password=PW)).status_code == 204 and q.get("/v1/auth/me").status_code == 401 and not left(t)
        with db.Session() as s: assert not left(x) and s.get(db.Person, x) is None and not s.scalars(A.select(db.SavedFit).where(db.SavedFit.body == x)).all() and not s.scalars(A.select(db.Job).where(db.Job.person_id == x)).all()
    with db.Session() as s: assert s.get(db.Shop, t) is None and not s.scalars(A.select(db.User).where(db.User.email == q.email)).all()
    cr = account("creator"); product(cr, {}); t = tenant(cr); assert cr.post("/v1/auth/delete-account", json=dict(password=PW)).status_code == 204
    with db.Session() as s: assert s.get(db.Shop, t) is None and not s.scalars(A.select(db.Product).where(db.Product.tenant_id == t)).all()
def test_waiting_limit(c, fakes, monkeypatch):
    monkeypatch.setattr(A, "MAX_WAITING", 1); _, h = shop(c); p = selling(c, h); f = f"{SH}/products/{p['id']}/fit"; a, b = account(), account()
    assert a.post(SH + "/body", json=BODY).status_code == 201 and b.post(SH + "/body", json=BODY).status_code == 429; worker.main(once=True); body_of(b)
    assert a.post(f, json=one(p)).status_code == 202 and b.post(f, json=one(p)).status_code == 429; worker.main("preview", once=True); assert b.post(f, json=one(p)).status_code == 202; worker.main("preview", once=True)
def test_worker_finds_a_customers_body_files(c, monkeypatch):
    monkeypatch.setattr(worker, "make_body", fake_body); q = account(); x = body_of(q); seen = []; v = db.STORAGE / "someshop/prod/v1"
    def run(cmd, **k): seen.append(cmd); d = v / "preview" / x / "size_z"; d.mkdir(parents=True); (d / "fit_report.json").write_text('{"status":"completed"}'); return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(worker.subprocess, "run", run); worker.fit_one(v, "z", M, x, "f", "cpu"); assert pathlib.Path(seen[0][2]).is_file() and (v / "preview" / x / "_body/body/body_fitted.glb").exists()
def test_size_advice():
    from advice import advise; b = dict(stature=170, chest_circumference=97, waist_circumference=80, hip_circumference=102, upper_arm_circumference=28); g = lambda c, **k: dict(dict(chest=c, hem=c + 4, length=66, upper_sleeve=.35 * c), **k); S = lambda *x: list(zip("SMLX", x))
    a = advise(S(g(94), g(104), g(110), g(130)), b); assert a["recommended"] == "L" and a["sizes"]["S"]["fit"] == "too_small" and a["sizes"]["X"]["fit"] == "loose" and a["sizes"]["L"]["room_cm"]["Chest"] == 13
    assert advise(S(g(94), g(104), g(110), g(130)), dict(b, waist_circumference=112, hip_circumference=112))["recommended"] == "X"      # a wide waist needs a bigger size than the chest alone
    a = advise(S(g(80), g(90)), b); assert a["recommended"] is None and a["nearest"] == "M" and "Chest" in a["sizes"]["M"]["places"]
    assert advise(S(g(80), g(87), g(96)), b, max_stretch=.5)["recommended"] == "M"
    assert advise(S(g(94), g(104), g(110), g(119)), b, tried=dict(L="does_not_fit"))["recommended"] == "X"      # a finished try-on overrules the estimate
    assert advise(S(g(110, length=100, hem=140, waist=78, waist_height=42, hip=120)), b)["sizes"]["S"]["places"] == ["Waist"] and advise([("S", {})], b) == dict(recommended=None, nearest=None, sizes={})
def test_only_the_chosen_size_is_simulated(c, fakes):
    _, h = shop(c); p = selling(c, h, ("S", "M", "L")); q = account(); body_of(q); f = f"{SH}/products/{p['id']}/fit"; S, M_, L = [z["id"] for z in p["sizes"]]
    r = q.get(f).json(); assert r["status"] == "none" and r["sizes"] == {} and set(r["advice"]["sizes"]) == {S, M_, L} and r["advice"]["recommended"] in (S, M_, L)      # advice before any simulation
    for bad in ({}, dict(size_id="x"), dict(size_id="0" * 32)): assert q.post(f, json=bad).status_code in (404, 422)
    assert q.post(f, json=dict(size_id=M_)).json()["waiting"] == {M_: "queued"} and q.post(f, json=dict(size_id=L)).json()["waiting"] == {M_: "queued", L: "queued"}
    worker.main("preview", once=True); assert [z for z, _ in fakes] == [M_, L] and set(q.get(f).json()["sizes"]) == {M_, L}; q.post(f, json=dict(size_id=M_)); worker.main("preview", once=True); assert len(fakes) == 2
    u = f"/v1/products/{p['id']}/preview"; assert c.post(u, json=dict(size_id=S, person_id="male"), headers=h).json()["size_id"] == S; worker.main("preview", once=True); assert fakes[2:] == [(S, "male")] and c.post(u, json=dict(size_id="0" * 32), headers=h).status_code == 404
def test_processes_can_create_a_new_database_together(tmp_path):
    for i in range(4):
        go = [subprocess.Popen([sys.executable, "-c", "import db, time, sys; time.sleep(max(0, float(sys.argv[1]) - time.time())); db.init()", str(time.time() + 1.5)], cwd=pathlib.Path(db.__file__).parent, env=dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path / f'new{i}.db'}"), stderr=subprocess.PIPE) for _ in range(4)]
        assert [(p.communicate()[1][-300:], p.returncode) for p in go] == [(b"", 0)] * 4
MORE = dict(belly_circumference=84, neck_circumference=33, back_length=40, arm_length=55, wrist_circumference=15.5, inseam=76, thigh_circumference=56, calf_circumference=36, upper_arm_circumference=28, shoulder_width=39)
def test_optional_body_measurements_reach_the_body(c, monkeypatch):
    import json; from jsonschema_check import valid
    got = []; monkeypatch.setattr(worker, "make_body", lambda d, dev="cpu": got.append(json.loads((d / "request.json").read_text())) or fake_body(d)); q = account(); body = dict(BODY, body_cm=dict(P, **MORE)); r = q.post(SH + "/body", json=body); assert r.status_code == 201, r.text
    worker.main(once=True); assert got[0]["measurements_m"]["inseam"] == .76 and len(got[0]["measurements_m"]) == 15 and valid("fit_request", got[0]); x = q.get(SH + "/body").json(); assert x["body_cm"]["calf_circumference"] == 36
    for bad in (dict(belly_circumference=60), dict(inseam=60), dict(inseam=95), dict(thigh_circumference=90), dict(neck_circumference=5)): assert q.post(SH + "/body", json=dict(body, body_cm=dict(P, **bad), replace=True)).status_code == 422
    assert q.get(SH + "/body").json()["id"] == x["id"]                                            # a refused change keeps the old body
    y = q.post(SH + "/body", json=dict(BODY, replace=True)).json(); assert y["id"] != x["id"] and "inseam" not in y["body_cm"] and not list(db.STORAGE.rglob(f"*{x['id']}*")); worker.main(once=True)
def test_a_size_is_the_garments_own_measurements(c):
    from test_api import G; _, h = shop(c); p = product(c, h, ()); u = f"/v1/products/{p['id']}"; post = lambda **k: c.post(u + "/sizes", json=k, headers=h).status_code
    dress = dict(chest=106, waist=96, hip=114, length=98, shoulder_width=43, sleeve_length=22, hem=130, upper_sleeve=38, neck_depth=13, armhole_depth=23)
    assert post(label="D", garment_cm=dress) == 201 and post(label="B", body_cm=P) == 422                                    # a person's body is not accepted
    assert post(label="X", garment_cm=dict(G, length=10)) == 422 and post(label="X", garment_cm={k: v for k, v in G.items() if k != "shoulder_width"}) == 422
    j, q = check(c, h, p); z = q["sizes"][0]; assert j["status"] == "completed", z["report"]; assert z["asked_cm"] == dress and all(abs(z["garment_cm"][k] - v) < .11 for k, v in dress.items()) and z["body_cm"] is None
    w = f"{u}/sizes/{z['id']}"; q = c.patch(w, json=dict(label="D2", garment_cm=G), headers=h).json()["sizes"][0]; assert q["label"] == "D2" and not q["checked"] and q["asked_cm"] == G
    for bad, why in ((dict(sleeve_length=60), "stretch fabric"), (dict(sleeve_length=9), "sleeve is too short"), (dict(upper_sleeve=70), "too wide for the armhole"), (dict(waist=90, length=42), "below the waist"), (dict(chest=56, shoulder_width=45, hem=57), "double it"), (dict(neck_width=40, shoulder_width=42), "neckline")):
        c.patch(w, json=dict(garment_cm=dict(G, **bad)), headers=h); j, q = check(c, h, p); assert why in q["sizes"][0]["report"]["errors"][0], (bad, q["sizes"][0]["report"])
    _, o = shop(c); assert c.patch(w, json=dict(label="Q"), headers=o).status_code == 404
def test_starting_sizes_can_be_sewn(c):
    for fabric in ("woven_nonstretch_v2", "stretch_knit_v0"):
        _, h = shop(c); p = product(c, h, (), fabric=fabric)
        for n, g in c.get(f"/static-size-chart?fabric={fabric}").json().items(): assert c.post(f"/v1/products/{p['id']}/sizes", json=dict(label=n, garment_cm=g), headers=h).status_code == 201
        j, q = check(c, h, p); assert j["status"] == "completed" and not any(z["report"]["warnings"] for z in q["sizes"]), q["sizes"]
def test_sizes_made_from_a_body_still_work(c):      # saved before garment measurements existed
    _, h = shop(c); p = product(c, h, ("M",))
    with db.Session() as s: z = s.get(db.Size, p["sizes"][0]["id"]); z.body_m, z.garment_m = {k: v / 100 for k, v in M.items()}, None; s.commit()
    j, q = check(c, h, p); assert j["status"] == "completed" and q["sizes"][0]["source"] == "body" and 110 < q["sizes"][0]["garment_cm"]["chest"] < 114
def test_guide_shows_every_measurement(c):
    keys = set(A.PersonCm.model_fields); js = (pathlib.Path(A.__file__).parent / "static/guide.js").read_text(); gj = (pathlib.Path(A.__file__).parent / "static/garment.js").read_text()
    for w in ("male", "female"): d = c.get(f"/static/guide/{w}.json").json(); assert set(d) == keys and all(len(x["line"]) >= 2 for x in d.values()) and c.get(f"/static/guide/{w}.glb").content[:4] == b"glTF"
    assert all(f"['{k}'" in js for k in keys) and all(f"['{k}'" in gj for k in A.GarmentCm.model_fields)
    for k, f in A.PersonCm.model_fields.items():      # the page and the service accept the same range
        import re; lo, hi = re.search(rf"\['{k}'.*, (\d+), (\d+)\]", js).groups(); m = {type(x).__name__: x for x in f.metadata} or {type(x).__name__: x for x in f.annotation.__args__[0].__metadata__} if f.metadata or hasattr(f.annotation, "__args__") and hasattr(f.annotation.__args__[0], "__metadata__") else None
        if m: assert (float(lo), float(hi)) == (m["Ge"].ge, m["Le"].le), k
def test_pages_open(c):
    for u in ("/", "/store", "/login", "/studio/" + "a" * 32, "/my-body"): assert "app.js" in c.get(u).text
    assert c.get("/nope").status_code == 404 and c.get("/static/..%2fapp.py").status_code == 404
def test_forms_show_every_required_field():      # the forms draw one group per name; '' is the required group. A body field outside it broke the page once
    import re
    for f, model in (("guide", A.PersonCm), ("garment", A.GarmentCm)):
        js = (pathlib.Path(A.__file__).parent / f"static/{f}.js").read_text(); need = {k for k, v in model.model_fields.items() if v.is_required()} | ({"shoulder_width", "sleeve_length"} if model is A.GarmentCm else set())      # needed by every garment with sleeves, see needs()
        assert set(re.findall(r"^  \['(\w+)', .*, '', \d+, \d+\]", js, re.M)) == need and len(re.findall(r"^  \['\w+', .*, '[^']*', \d+, \d+\]", js, re.M)) == len(model.model_fields)
def test_most_likely_size_is_tried_first(c, monkeypatch):
    import threading, time; seen, now, most, lock = [], [], [], threading.Lock()
    def fit(v, z, m, body, fabric, dev):
        with lock: seen.append(z); now.append(z); most.append((len(seen), len(now)))
        time.sleep(.2)
        with lock: now.remove(z)
        return dict(status="low_confidence")
    monkeypatch.setattr(worker, "make_body", fake_body); monkeypatch.setattr(worker, "fit_one", fit); monkeypatch.setattr(worker, "device", lambda: "cuda:0"); _, h = shop(c); p = product(c, h, ()); u = f"/v1/products/{p['id']}"
    from test_api import G
    for n, chest in (("S", 100), ("M", 108), ("L", 116), ("XL", 126)): c.post(u + "/sizes", json=dict(label=n, garment_cm=dict(G, chest=chest)), headers=h)
    check(c, h, p); c.post(u + "/variants", json=dict(name="Red", colour="#aa0000"), headers=h); assert c.post(u + "/publish", headers=h).status_code == 200
    c.post(u + "/preview", json=dict(person_id="female"), headers=h); worker.main("preview", once=True); name = {z["id"]: z["label"] for z in c.get(u, headers=h).json()["sizes"]}; import json; chest = json.loads(worker.BODIES["female"].read_text())["measurements_m"]["chest_circumference"] * 100
    usual = lambda z: abs(dict(S=100, M=108, L=116, XL=126)[name[z]] / chest - 1.13); assert seen[0] == min(name, key=usual) and len(seen) == 4
    assert most[1][1] == 1 or most[1][0] == 2; assert max(n for _, n in most) == 2 and most[0] == (1, 1)      # first alone, then never more than two at once
def test_old_open_tabs_learn_about_a_new_site_version(c):
    _, h = shop(c); p = product(c, h, ()); r = c.get("/v1/auth/me"); assert r.headers["x-site-version"] == c.get("/v1/shopping/products").headers["x-site-version"]
    r = c.post(f"/v1/products/{p['id']}/sizes", json=dict(label="M", body_cm=P), headers=h); assert r.status_code == 422 and "out of date: reload" in r.json()["detail"][0]["msg"]      # the old form asked for a body
def test_advice_for_relaxed_knits():      # makers sell T-shirts larger than the body, not smaller like tights
    from advice import advise; b = dict(stature=175, chest_circumference=99, waist_circumference=85, hip_circumference=99); S = [(n, dict(chest=c, hem=c, length=74)) for n, c in zip("SML", (97, 107, 117))]
    assert advise(S, b, max_stretch=.25, relaxed=True)["recommended"] == "M" and advise(S, b, max_stretch=.25)["recommended"] == "S"
    assert advise([("S", dict(chest=70, length=70))], b, max_stretch=.25, relaxed=True)["recommended"] is None
def test_start_from_a_design(c):
    q = account("creator"); ds = q.get("/v1/designs").json(); assert len(ds) == 11 and account().get("/v1/designs").status_code == 403 and q.post("/v1/designs/nope").status_code == 404
    p = q.post("/v1/designs/sweatshirt").json(); worker.main(once=True); p = q.get("/v1/products/" + p["id"]).json()
    assert p["status"] == "draft" and p["relaxed"] and p["stretch"] and p["sleeve"] == "long" and [z["label"] for z in p["sizes"]] == ["XXS", "XS", "S", "M", "L", "XL", "XXL", "3XL", "4XL", "5XL"] and all(z["report"]["ok"] for z in p["sizes"]) and p["blockers"] == ["set a price"]
    f = {x["name"]: x for x in q.get("/v1/fabrics").json()}; assert f[p["fabric"]]["weight_gsm"] == 350 and not any(x["calibrated"] for x in f.values())
def test_strap_top(c):
    q = account("creator"); p = q.post("/v1/designs/cup-cami").json(); u = "/v1/products/" + p["id"]; worker.main(once=True); p = q.get(u).json(); M = next(z for z in p["sizes"] if z["label"] == "M")
    assert all(z["report"]["ok"] for z in p["sizes"]) and p["sleeve"] == "straps" and M["garment_cm"]["chest"] == 73 and M["garment_cm"]["underbust_depth"] == 26.2
    assert q.patch(u, json=dict(fabric="woven_linen_v1")).status_code == 422 and q.patch(u, json=dict(fabric="knit_fleece_v1")).status_code == 422      # has to stretch and fit closely
    assert q.patch(f"{u}/sizes/{M['id']}", json=dict(garment_cm=dict(chest=73, length=52, hem=86, waist=67, waist_height=50))).status_code == 200; q.post(u + "/digitize"); worker.main(once=True); M = next(z for z in q.get(u).json()["sizes"] if z["label"] == "M"); assert "at least 3 cm below the waist" in M["report"]["errors"][0]
    t = q.post("/v1/products", json=dict(title="Tee")).json(); r = q.post(f"/v1/products/{t['id']}/sizes", json=dict(label="M", garment_cm=dict(chest=100, length=70, hem=100))); assert r.status_code == 422 and "shoulder width, sleeve length" in r.text      # sleeves need theirs
def test_strap_top_advice():      # sizes of a corset top on sale, on the three sample bodies
    from advice import advise; S = [(n, dict(chest=c, waist=w, hem=h, length=52, armhole_depth=20)) for n, c, w, h in (("S", 68, 62, 80), ("M", 73, 67, 86), ("L", 79, 73, 93), ("XL", 84, 78, 99))]
    for want, b in (("S", (83, 67, 91)), ("M", (90, 74, 98)), ("XL", (104, 88, 110))): assert advise(S, dict(stature=165, chest_circumference=b[0], waist_circumference=b[1], hip_circumference=b[2]), max_stretch=.5, straps=True)["recommended"] == want
def test_every_kind_of_garment_can_be_created_and_measured(c):
    import app as A; q = TestClient(A.app); assert q.post("/v1/auth/signup", json=dict(email="kinds@example.com", password="correct horse", role="creator", shop_name="Kinds")).status_code == 201; ts = q.get("/v1/garment-types").json(); assert {t["shape"]["chest"] > 0 and t["fabric"] in t["fabrics"] for t in ts} == {True} and len(ts) == len(A.DESIGNS)
    for t in ts:
        p = q.post("/v1/products", json=dict(title=t["label"], category=t["key"], fabric=t["fabric"])).json(); u = f"/v1/products/{p['id']}"; assert (p["category"], p["sleeve"]) == (t["key"], t["sleeve"])
        g = q.get("/static-size-chart", params=dict(fabric=t["fabric"], category=t["key"])).json(); assert "M" in g and q.post(u + "/sizes", json=dict(label="M", garment_cm=g["M"])).status_code == 201
        if t["needs"]: r = q.post(u + "/sizes", json=dict(label="X", garment_cm={k: v for k, v in g["M"].items() if k != "hip"})); assert r.status_code == 422 and "hip" in r.json()["detail"]
    assert q.post("/v1/products", json=dict(title="x", category="trousers")).status_code == 422 and q.post("/v1/products", json=dict(title="x", category="sweatshirt", fabric="woven_linen_v1")).status_code == 422
    p = q.post("/v1/products", json=dict(title="x", category="t_shirt", fabric="knit_compression_v1")).json(); u = f"/v1/products/{p['id']}"; v = p["construction_version"]
    p = q.patch(u, json=dict(category="polo")).json(); assert p["construction_version"] == v; p = q.patch(u, json=dict(category="long_sleeve_top")).json(); assert p["construction_version"] == v + 1 and p["sleeve"] == "long"
    q.post(u + "/sizes", json=dict(label="M", garment_cm=dict(chest=88, length=64, shoulder_width=33, sleeve_length=60, hem=88))); assert q.patch(u, json=dict(category="strap_top")).status_code == 409
    assert q.get("/static-size-chart?category=a_line_dress&fabric=knit_compression_v1").json() == {}
    old = q.post("/v1/products", json=dict(title="old", sleeve="long", fabric="stretch_knit_v0")).json(); assert old["category"] == "long_sleeve_top"      # as made before there were kinds
def test_queue_shows_own_try_ons_and_hides_others(c):
    import app as A; a, b = TestClient(A.app), TestClient(A.app)
    for q, n in ((a, "qa"), (b, "qb")): q.post("/v1/auth/signup", json=dict(email=n + "@example.com", password="correct horse", role="creator", shop_name=n))
    p = a.post("/v1/products", json=dict(title="Secret coat", category="t_shirt", fabric="knit_jersey_mid_v1")).json()
    with db.Session() as s: s.add(db.Job(tenant_id=p and s.get(db.Product, p["id"]).tenant_id, product_id=p["id"], kind="preview", person_id="male_s", version=1, status="processing", progress=40)); s.commit()
    mine = [j for j in a.get("/v1/queue").json() if j["mine"]]; assert [(j["title"], j["body"], j["progress"]) for j in mine] == [("Secret coat", "Male S", 40)]
    r = b.get("/v1/queue"); assert any(j["progress"] == 40 for j in r.json()) and not any(j["mine"] for j in r.json()) and "Secret" not in r.text and p["id"] not in r.text; assert TestClient(A.app).get("/v1/queue").status_code == 401
    with db.Session() as s: s.query(db.Job).filter_by(product_id=p["id"]).delete(); s.commit()
def test_progress_ignores_files_of_an_earlier_run(tmp_path):
    import time, worker; t = time.time(); (tmp_path / "sim.progress").write_text("0.500"); assert worker.part_done(tmp_path, t - 5, False) == .5 and worker.part_done(tmp_path, t - 5, True) == pytest.approx(.3) and worker.part_done(tmp_path, t + 60, False) == .1

def test_belly_in_size_advice():      # a dress that passes the waist and hips can still be too small at the belly
    from advice import advise, room; b = dict(stature=165, chest_circumference=90, waist_circumference=74, hip_circumference=98); D = [("M", dict(chest=102, waist=88, waist_height=43, hip=108, hip_height=63, hem=120, length=98))]
    a, z = (advise(D, dict(b, **k))["sizes"]["M"] for k in ({}, dict(belly_circumference=98))); assert "Belly" not in a["room_cm"] and a["fit"] != "too_small" and z["fit"] == "too_small" and z["places"] == ["Belly"], (a, z)
    short = dict(chest=100, hem=100, length=48); assert "Belly" in room(short, dict(b, belly_circumference=98)) and room(short, dict(b, belly_circumference=98))["Hem"][1] > room(short, b)["Hem"][1]      # a top that ends on the belly
