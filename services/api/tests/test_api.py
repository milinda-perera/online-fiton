import io, json, os, pathlib, sys, tempfile
os.environ["VFP_DATA"] = tempfile.mkdtemp(); os.environ.pop("DATABASE_URL", None); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pytest
from fastapi.testclient import TestClient
from PIL import Image
import app as A, db, worker
M = dict(stature=175, chest_circumference=100, waist_circumference=88, hip_circumference=99)
@pytest.fixture(scope="module")
def c():
    with TestClient(A.app) as c: yield c
G = dict(chest=112, length=66, shoulder_width=45, sleeve_length=22, hem=114)      # a T-shirt, measured lying flat
def shop(c, n="A"):      # a shop from before accounts, opened with its key
    k = db.uid()
    with db.Session() as s: x = db.Shop(name=n, key_hash=A.sha(k.encode())); s.add(x); s.commit(); return x.id, {"X-Shop-Key": k}
def product(c, h, sizes=("M",), **k):
    p = c.post("/v1/products", json=dict(title="Tee", price_cents=2500, **k), headers=h).json()
    for z in sizes: p = c.post(f"/v1/products/{p['id']}/sizes", json=dict(label=z, garment_cm=G), headers=h).json()
    return p
def check(c, h, p): j = c.post(f"/v1/products/{p['id']}/digitize", headers=h); assert j.status_code == 202; worker.main(once=True); return c.get(f"/v1/jobs/{j.json()['id']}", headers=h).json(), c.get(f"/v1/products/{p['id']}", headers=h).json()

def test_full_workflow_to_published(c):
    sid, h = shop(c); p = product(c, h); u = f"/v1/products/{p['id']}"
    r = c.post(u + "/publish", headers=h); assert r.status_code == 409 and len(r.json()["detail"]["blockers"]) == 2
    c.post(u + "/variants", json=dict(name="Navy", colour="#17233d"), headers=h)
    assert c.get(f"/v1/catalog/{sid}").json() == []
    j, p = check(c, h, p); assert j["status"] == "completed", (j, p)
    g = p["sizes"][0]["garment_cm"]; assert 105 < g["chest"] < 125 and 50 < g["length"] < 70
    assert c.post(u + "/publish", headers=h).json()["status"] == "published"
    pub = c.get(f"/v1/catalog/{sid}").json(); assert len(pub) == 1 and "blockers" not in pub[0] and "status" not in pub[0]
    # colour changes keep it published and validated; construction changes do not
    v = c.post(u + "/variants", json=dict(name="Red", colour="#aa0000"), headers=h).json(); assert v["status"] == "published" and not v["blockers"]
    v = c.post(u + "/sizes", json=dict(label="L", garment_cm=dict(G, chest=118)), headers=h).json()
    assert v["status"] == "draft" and not v["sizes"][0]["checked"] and c.get(f"/v1/catalog/{sid}").json() == []
def test_tenant_isolation(c):
    _, a = shop(c, "A"); _, b = shop(c, "B"); p = product(c, a); u = f"/v1/products/{p['id']}"; z = p["sizes"][0]["id"]
    p = c.post(u + "/variants", json=dict(name="N", colour="#000000"), headers=a).json(); v = p["variants"][0]["id"]
    j = c.post(u + "/digitize", headers=a).json()["id"]; f = dict(file=("x", b"{}"))
    calls = [("get", u, {}), ("patch", u, dict(json=dict(title="x"))), ("delete", u, {}), ("post", u + "/sizes", dict(json=dict(label="Q"))), ("delete", f"{u}/sizes/{z}", {}), ("put", f"{u}/sizes/{z}/pattern", dict(files=f)),
             ("post", u + "/variants", dict(json=dict(name="Q", colour="#000000"))), ("delete", f"{u}/variants/{v}", {}), ("put", f"{u}/variants/{v}/print", dict(files=f)), ("get", f"{u}/variants/{v}/print", {}), ("patch", f"{u}/variants/{v}", dict(json=dict(name="Q"))), ("delete", f"{u}/variants/{v}/print", {}),
             ("post", u + "/digitize", {}), ("post", u + "/publish", {}), ("post", u + "/preview", {}), ("get", u + "/preview/male/summary.json", {}), ("post", u + "/unpublish", {}), ("get", f"/v1/jobs/{j}", {})]
    for m, url, k in calls:
        assert c.request(m, url, headers=b, **k).status_code == 404, (m, url)
        assert c.request(m, url, **k).status_code == 401, (m, url)
    assert c.get("/v1/products", headers=b).json() == [] and c.get(u, headers=a).status_code == 200
    worker.main(once=True)
def test_pattern_import(c):
    _, h = shop(c); p = c.post("/v1/products", json=dict(title="Imported", price_cents=1), headers=h).json(); u = f"/v1/products/{p['id']}"
    p = c.post(u + "/sizes", json=dict(label="M"), headers=h).json(); z = f"{u}/sizes/{p['sizes'][0]['id']}/pattern"
    good = json.load(open(A.ROOT / "phase1/out_male/size_M/pattern/teagan_panels.json"))
    put = lambda d: c.put(z, files=dict(file=("../../evil.json", d if isinstance(d, bytes) else json.dumps(d))), headers=h)
    for bad in (b"not json", b"[]", {"schema_version": "1.0"}, dict(good, units="mm"), b"[" * 100000): assert put(bad).status_code == 422
    assert put(b" " * 2_000_001).status_code == 413
    assert put(good).status_code == 200; j, q = check(c, h, p); assert j["status"] == "completed" and q["sizes"][0]["source"] == "uploaded pattern"
    mm = json.loads(json.dumps(good))                       # ten times too small: must be caught by validation, not published
    for q in mm["panels"].values(): q["outline_m"] = [[x / 10, y / 10] for x, y in q["outline_m"]]; q["points"] = {k: [x / 10, y / 10] for k, (x, y) in q["points"].items()}
    put(mm); j, q = check(c, h, p); assert j["status"] == "needs_review" and not q["sizes"][0]["report"]["ok"]
    broken = json.loads(json.dumps(good)); broken["panels"]["front"]["points"] = {}; put(broken); j, q = check(c, h, p); assert j["status"] == "needs_review"
    assert c.post(u + "/publish", headers=h).status_code == 409 and not list(db.DATA.rglob("*evil*"))
def test_prints(c):
    _, h = shop(c); p = product(c, h, ()); u = f"/v1/products/{p['id']}/variants"
    v = c.post(u, json=dict(name="Logo", colour="#ffffff"), headers=h).json()["variants"][0]["id"]; b = io.BytesIO(); Image.new("RGB", (40, 30), "red").save(b, "JPEG")
    assert c.put(f"{u}/{v}/print", files=dict(file=("a.png", b"<svg onload=alert(1)>")), headers=h).status_code == 422
    assert c.put(f"{u}/{v}/print", files=dict(file=("a.jpg", b.getvalue())), headers=h).json()["variants"][0]["has_print"]
    r = c.get(f"{u}/{v}/print", headers=h); assert r.headers["content-type"] == "image/png" and Image.open(io.BytesIO(r.content)).size == (40, 30)
def test_input_rules(c):
    _, h = shop(c); p = product(c, h); u = f"/v1/products/{p['id']}"; post = lambda s, b: c.post(u + s, json=b, headers=h).status_code
    assert post("/sizes", dict(label="M", garment_cm=G)) == 409 and post("/sizes", dict(label="X", garment_cm=dict(G, chest=1.0))) == 422
    assert post("/variants", dict(name="x", colour="red")) == 422 and c.patch(u, json=dict(fabric="../x"), headers=h).status_code == 422
    assert c.post("/v1/products", json=dict(title="x", price_cents=-1), headers=h).status_code == 422
def test_edit_during_job_is_not_validated(c, monkeypatch):
    _, h = shop(c); p = product(c, h); real = worker.size_report
    def edit(z, d, *a): c.post(f"/v1/products/{p['id']}/sizes", json=dict(label="L", garment_cm=G), headers=h); return real(z, d, *a)
    monkeypatch.setattr(worker, "size_report", edit); j, q = check(c, h, p)
    assert j["error_code"] == "superseded_by_edit" and not any(z["checked"] for z in q["sizes"])
def test_crashed_worker_job_is_retried(c):
    _, h = shop(c); p = product(c, h); j = c.post(f"/v1/products/{p['id']}/digitize", headers=h).json()["id"]
    with db.Session() as s: s.get(db.Job, j).status = "processing"; s.commit()
    worker.main(once=True); r = c.get(f"/v1/jobs/{j}", headers=h).json(); assert r["status"] == "completed" and r["retries"] == 1
def test_delete_removes_files(c):
    sid, h = shop(c); p = product(c, h); check(c, h, p); d = db.STORAGE / sid / p["id"]; assert d.exists()
    assert c.delete(f"/v1/products/{p['id']}", headers=h).status_code == 204 and not d.exists()
    assert c.delete("/v1/shop", headers=h).status_code == 204 and c.get("/v1/shop", headers=h).status_code == 401

def fake_fit(seen):
    def f(vdir, zid, m, body, fabric, dev):
        assert (vdir / zid / "pattern/teagan_panels.json").exists(); seen.append((zid, body)); d = vdir / "preview" / body / f"size_{zid}"; (d / "fitted").mkdir(parents=True, exist_ok=True); (d / "fitted/fit_phase0.glb").write_bytes(b"glTF"); (d / "secret.txt").write_text("x")
        r = dict(status="does_not_fit" if body == "male" else "low_confidence", impossible_reason="sleeves" if body == "male" else None, artifacts=dict(glb="/home/x")); (d / "fit_report.json").write_text(json.dumps(r)); return r
    return f
def test_preview(c, monkeypatch):
    seen = []; monkeypatch.setattr(worker, "fit_one", fake_fit(seen)); _, h = shop(c); _, other = shop(c); p = product(c, h, ("S", "M")); u = f"/v1/products/{p['id']}"
    assert c.post(u + "/preview", headers=h).status_code == 409                      # needs a passed garment check
    check(c, h, p); j = c.post(u + "/preview", headers=h).json(); assert c.post(u + "/preview", headers=h).json()["id"] == j["id"]
    worker.main("digitize", once=True); assert not seen                               # each worker takes only its own kind
    worker.main("preview", once=True); q = c.get(u, headers=h).json(); assert len(seen) == 4 and q["last_preview"]["status"] == "completed" and q["last_job"]["status"] == "completed"
    z = q["sizes"][0]; assert z["fit"]["male"] == dict(status="does_not_fit", reason="sleeves") and z["fit"]["female"]["status"] == "low_confidence"
    v = f"{u}/preview/female"; assert c.get(v + "/summary.json", headers=h).json()["labels"][z["id"]] == "S" and c.get(f"{v}/size_{z['id']}/fitted/fit_phase0.glb", headers=h).content == b"glTF"
    assert "artifacts" not in c.get(f"{v}/size_{z['id']}/fit_report.json", headers=h).json()
    for bad in (f"size_{z['id']}/secret.txt", f"size_{z['id']}/..%2f..%2fchart.json", "..%2f..%2f..%2fdev.db"): assert c.get(f"{v}/{bad}", headers=h).status_code == 404
    assert c.get(f"{v}/size_{z['id']}/fitted/fit_phase0.glb", headers=other).status_code == 404 and c.get(v + "/summary.json").status_code == 401
    assert c.delete(f"{u}/sizes/{z['id']}", headers=h).status_code == 200             # its results go; those of the other size stay
    assert c.get(f"{v}/size_{z['id']}/fitted/fit_phase0.glb", headers=h).status_code == 404 and [set(x["fit"]) for x in c.get(u, headers=h).json()["sizes"]] == [{"male", "female"}]
def test_preview_stops_after_edit_and_reports_crash(c, monkeypatch):
    _, h = shop(c); p = product(c, h, ("S", "M", "L")); u = f"/v1/products/{p['id']}"; check(c, h, p); seen = []; f = fake_fit(seen)
    def edit(*a): c.patch(u, json=dict(fabric="woven_nonstretch_v0"), headers=h) if not seen else None; return f(*a)
    monkeypatch.setattr(worker, "fit_one", edit); j = c.post(u + "/preview", headers=h).json()["id"]; worker.main("preview", once=True)
    assert c.get(f"/v1/jobs/{j}", headers=h).json()["error_code"] == "superseded_by_edit"
    check(c, h, p)
    def boom(*a): raise RuntimeError("x")
    monkeypatch.setattr(worker, "fit_one", boom); j = c.post(u + "/preview", headers=h).json()["id"]; worker.main("preview", once=True)
    assert c.get(f"/v1/jobs/{j}", headers=h).json()["error_code"] == "worker_error"

def test_print_placement(c):
    _, h = shop(c); p = product(c, h); u = f"/v1/products/{p['id']}"; check(c, h, p); p = c.post(u + "/variants", json=dict(name="Logo", colour="#ffffff"), headers=h).json(); w = f"{u}/variants/{p['variants'][0]['id']}"
    c.post(u + "/publish", headers=h); place = lambda **k: c.patch(w, json=dict(print=k), headers=h)
    assert place(width_cm=20).status_code == 409                                      # no print yet
    b = io.BytesIO(); Image.new("RGBA", (8, 8), "red").save(b, "PNG"); q = c.put(w + "/print", files=dict(file=("a.png", b.getvalue())), headers=h).json()["variants"][0]["print"]; assert q["side"] == "front" and q["width_cm"] == 25
    q = place(side="back", width_cm=30, top_cm=5, x_cm=-2).json(); assert q["variants"][0]["print"]["side"] == "back" and q["status"] == "published"      # visual change: stays published
    for bad in (dict(side="sleeve"), dict(width_cm=500), dict(top_cm=-1), dict(x_cm="NaN")): assert place(**bad).status_code == 422
    q = c.delete(w + "/print", headers=h).json()["variants"][0]; assert not q["has_print"] and q["print"] is None
def test_old_database_gets_new_column(tmp_path):
    import sqlite3, subprocess
    f = tmp_path / "old.db"; k = sqlite3.connect(f); k.execute("CREATE TABLE garment_variants (id VARCHAR(32) PRIMARY KEY, name VARCHAR(80))"); k.execute("INSERT INTO garment_variants VALUES ('a','Navy')"); k.commit(); k.close()
    for _ in range(2): subprocess.run([sys.executable, "-c", "import db; db.init()"], cwd=pathlib.Path(db.__file__).parent, env=dict(os.environ, DATABASE_URL=f"sqlite:///{f}"), check=True)
    assert sqlite3.connect(f).execute("SELECT id, name, print_placement FROM garment_variants").fetchall() == [("a", "Navy", None)]

P = dict(stature=165, chest_circumference=95, waist_circumference=68, hip_circumference=98, underbust_circumference=76)
def fake_body(d, dev="cpu"):
    b = d / "_body/body"; b.mkdir(parents=True); (b / "body_fitted.glb").write_bytes(b"glTF"); assert json.loads((d / "request.json").read_text())["gender"] == 1.0
    return dict(fit_quality=dict(max_abs_error_m=0.004), measurements=dict(stature=dict(value=1.65)))
def test_people(c, monkeypatch):
    monkeypatch.setattr(worker, "make_body", fake_body); sid, h = shop(c); _, other = shop(c); add = lambda **k: c.post("/v1/people", json=dict(dict(name="Ann", build="female", body_cm=P), **k), headers=h)
    x = add().json(); u = f"/v1/people/{x['id']}"; assert x["status"] == "queued" and add().status_code == 409
    for bad in (dict(name="B", build="x"), dict(name="B", body_cm=dict(P, underbust_circumference=99)), dict(name="B", body_cm=dict(P, stature=20)), dict(name="B", body_cm=dict(stature=165))): assert add(**bad).status_code == 422
    p = product(c, h); q = f"/v1/products/{p['id']}"; check(c, h, p)                      # the same worker run also makes the body
    x = c.get("/v1/people", headers=h).json()[0]; assert x["status"] == "ready" and x["report"]["max_error_cm"] == 0.4
    assert c.get(u + "/view/size_body/body/body_fitted.glb", headers=h).content == b"glTF" and c.get(u + "/view/size_body/fit_report.json", headers=h).json()["status"] == "body_only" and c.get(u + "/view/request.json", headers=h).status_code == 404
    for m, url in (("get", u + "/view/summary.json"), ("delete", u)): assert c.request(m, url, headers=other).status_code == 404 and c.request(m, url).status_code == 401
    assert c.get("/v1/people", headers=other).json() == []
    o = product(c, other); check(c, other, o); assert c.post(f"/v1/products/{o['id']}/preview", json=dict(person_id=x["id"]), headers=other).status_code == 404      # not someone else's person
    seen = []; monkeypatch.setattr(worker, "fit_one", fake_fit(seen)); assert c.post(q + "/preview", json=dict(person_id=x["id"]), headers=h).json()["person_id"] == x["id"]; worker.main("preview", once=True)
    assert [b for _, b in seen] == [x["id"]] and list(c.get(q, headers=h).json()["sizes"][0]["fit"]) == [x["id"]] and c.get(f"{q}/preview/{x['id']}/summary.json", headers=h).json()["bodies"] == [dict(id=x["id"], name="Ann")]
    assert list((db.STORAGE / sid).rglob(f"*{x['id']}*")) and c.delete(u, headers=h).status_code == 204 and not list((db.STORAGE / sid).rglob(f"*{x['id']}*"))      # nothing about the person is left
    assert c.get("/v1/people", headers=h).json() == [] and c.get(q, headers=h).json()["sizes"][0]["fit"] == {} and c.get(f"{q}/preview/{x['id']}/summary.json", headers=h).status_code == 404
def test_person_deleted_during_try_on(c, monkeypatch):
    monkeypatch.setattr(worker, "make_body", fake_body); sid, h = shop(c); x = c.post("/v1/people", json=dict(name="Ann", build="female", body_cm=P), headers=h).json()["id"]; p = product(c, h, ("S", "M")); check(c, h, p); seen = []; f = fake_fit(seen)
    def gone(*a): r = f(*a); c.delete(f"/v1/people/{x}", headers=h); return f(*a)
    monkeypatch.setattr(worker, "fit_one", gone); c.post(f"/v1/products/{p['id']}/preview", json=dict(person_id=x), headers=h); worker.main("preview", once=True); assert not list((db.STORAGE / sid).rglob(f"*{x}*"))
def test_failed_body_is_reported(c, monkeypatch):
    def boom(d, dev="cpu"): raise RuntimeError("x")
    monkeypatch.setattr(worker, "make_body", boom); _, h = shop(c); c.post("/v1/people", json=dict(name="Ann", build="female", body_cm=P), headers=h); worker.main(once=True); assert c.get("/v1/people", headers=h).json()[0]["status"] == "failed"
def test_stretch_garment_and_sleeves(c):
    _, h = shop(c); p = product(c, h, (), fabric="stretch_knit_v0"); u = f"/v1/products/{p['id']}"; c.post(u + "/sizes", json=dict(label="M", garment_cm=dict(chest=88, length=64, shoulder_width=33, sleeve_length=60, hem=88)), headers=h)
    j, q = check(c, h, p); g = q["sizes"][0]["garment_cm"]; assert j["status"] == "completed", q["sizes"][0]["report"]; assert g["sleeve_opening"] < 20 and g["sleeve_length"] == 60      # a long sleeve gets a tight cuff
    q = c.patch(u, json=dict(fabric="woven_nonstretch_v2"), headers=h).json(); assert not q["sizes"][0]["checked"]; j, q = check(c, h, q); assert "need the stretch fabric" in q["sizes"][0]["report"]["errors"][0]
    assert c.post("/v1/products", json=dict(title="x", sleeve="long"), headers=h).status_code == 422
