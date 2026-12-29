"""Real-life checks: what is recorded, that the prediction is a copy, who can see it, deletion."""
import csv, io
from test_api import A, G, c, check, db, fake_body, fake_fit, product, shop, worker      # c is the client fixture
from test_store import BODY, P, account
import pytest
U = "/v1/wear-tests"
@pytest.fixture
def setup(c, monkeypatch):
    monkeypatch.setattr(worker, "make_body", fake_body); monkeypatch.setattr(worker, "fit_one", fake_fit([])); _, h = shop(c); p = product(c, h, ("M", "L"))
    x = c.post("/v1/people", json=dict(name="Ann", build="female", body_cm=P), headers=h).json(); return h, p, x
def body(p, x, **k): return dict(dict(product_id=p["id"], size_id=p["sizes"][0]["id"], person_id=x["id"], could_wear=True, felt={"Chest": "snug"}, note="=1+1"), **k)
def test_record_compare_delete(c, setup):
    h, p, x = setup; post = lambda **k: c.post(U, json=body(p, x, **k), headers=h); assert post().status_code == 409      # body and garment are not ready
    check(c, h, p); worker.main(once=True); M, L = [z["id"] for z in p["sizes"]]
    for bad, code in ((dict(size_id="0" * 32), 404), (dict(preferred="0" * 32), 404), (dict(person_id="female"), 404), (dict(felt={"Chest": "nice"}), 422), (dict(felt={"Knee": "snug"}), 422)): assert post(**bad).status_code == code, bad
    r = post(preferred=L); assert r.status_code == 201, r.text; w = r.json(); q = w["predicted"]
    assert w["person"] == "Ann" and w["preferred"] == "L" and w["simulated"] is None and q["size"] == "M" and q["girth_cm"]["Chest"] == [G["chest"], P["chest_circumference"]] and "Hem" not in q["girth_cm"] and q["fit"] != "too_small"
    assert post(preferred="none").json()["preferred"] == "" and post().json()["preferred"] is None
    c.post(f"/v1/products/{p['id']}/preview", json=dict(person_id=x["id"], size_id=M), headers=h); worker.main("preview", once=True); got = c.get(U, headers=h).json(); assert len(got) == 3 and all(g["simulated"] for g in got)      # a later try-on is added
    c.patch(f"/v1/products/{p['id']}/sizes/{M}", json=dict(garment_cm=dict(G, chest=140)), headers=h); same = next(g for g in c.get(U, headers=h).json() if g["id"] == w["id"]); assert same["predicted"] == q and same["simulated"]      # editing the garment changes nothing here
    f = c.get(U + ".csv", headers=h); rows = list(csv.DictReader(io.StringIO(f.text))); assert len(rows) == 3 and rows[0]["note"] == "'=1+1" and rows[0]["Chest felt"] == "snug" and float(rows[0]["Chest garment_cm"]) == G["chest"] and "Ann" not in f.text
    assert c.delete(f"{U}/{w['id']}", headers=h).status_code == 204 and len(c.get(U, headers=h).json()) == 2
    assert c.delete("/v1/people/" + x["id"], headers=h).status_code == 204 and c.get(U, headers=h).json() == []      # the wearer's data goes with them
def test_private_and_deleted_with_product_and_shop(c, setup):
    h, p, x = setup; check(c, h, p); worker.main(once=True); w = c.post(U, json=body(p, x), headers=h).json(); _, o = shop(c, "B"); cu = account()
    assert c.get(U, headers=o).json() == [] and c.delete(f"{U}/{w['id']}", headers=o).status_code == 404 and c.post(U, json=body(p, x), headers=o).status_code == 404 and len(c.get(U + ".csv", headers=o).text.splitlines()) == 1
    assert cu.get(U).status_code == 403 and c.get(U).status_code == 401
    assert c.delete(f"/v1/products/{p['id']}", headers=h).status_code == 204 and c.get(U, headers=h).json() == []
    p = product(c, h); check(c, h, p); assert c.post(U, json=body(p, x), headers=h).status_code == 201 and c.delete("/v1/shop", headers=h).status_code == 204
    with db.Session() as s: assert not s.scalars(A.select(db.WearTest)).all()
def test_restart_does_not_use_up_tries_and_queue_place(c):      # stopping the site is not a crash; the page can say how many try-ons are first
    from test_api import product, shop; _, h = shop(c); p = product(c, h, ("S", "M")); u = f"/v1/products/{p['id']}"; c.post(u + "/digitize", headers=h); worker.main(once=True); z = c.get(u, headers=h).json()["sizes"]
    a, b = (c.post(u + "/preview", json=dict(size_id=x["id"], person_id="male"), headers=h).json() for x in z[:2]); assert (a["ahead"], b["ahead"]) == (0, 1)
    def crash(asked):
        with db.Session() as s: assert worker.claim(s, "preview") == a["id"]
        if asked: worker.stopped("preview").touch()
        worker.recover("preview"); return c.get(f"/v1/jobs/{a['id']}", headers=h).json()
    assert [crash(True)["retries"] for _ in range(4)] == [0] * 4 and crash(False)["retries"] == 1 and not worker.stopped("preview").exists()
def test_try_ons_run_side_by_side_and_stop_cleanly(tmp_path):      # a real worker process with a pretend simulation
    import os, pathlib, signal, subprocess, sys, time
    code = "import sys, time, pathlib; sys.path.insert(0, '.'); import worker as w; w.device = lambda: 'cpu'; w.recover = lambda k: None; w.free_mb = lambda: 9999; ids = iter(['a', 'b']); w.claim = lambda s, k: next(ids, None); n = w.time.sleep; w.time.sleep = lambda t: n(min(t, .1)); w.run_preview = lambda j: (pathlib.Path(sys.argv[1], j).touch(), n(30)); w.main('preview')"
    q = subprocess.Popen([sys.executable, "-c", code, str(tmp_path)], cwd=pathlib.Path(worker.__file__).parent, env=dict(os.environ, VFP_DATA=str(tmp_path / "data")), stderr=subprocess.DEVNULL); end = time.time() + 20
    while time.time() < end and not ((tmp_path / "a").exists() and (tmp_path / "b").exists()): time.sleep(.1)
    assert (tmp_path / "a").exists() and (tmp_path / "b").exists(); q.send_signal(signal.SIGTERM); assert q.wait(5) == 0 and (tmp_path / "data/stopped-preview").exists()
