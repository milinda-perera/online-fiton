"""Saved fits: never simulated twice, deleted when the garment or the body changes, files go with the rows."""
import json, shutil
import pytest
from test_api import A, G, P, c, check, db, fake_body, fake_fit, product, shop, worker      # c is the client fixture
from test_store import SH, account, body_of, one, selling
import fits
@pytest.fixture
def seen(monkeypatch): x = []; monkeypatch.setattr(worker, "make_body", fake_body); monkeypatch.setattr(worker, "fit_one", fake_fit(x)); return x
def rows(p):
    ids = [z["id"] for z in p["sizes"]]
    with db.Session() as s: return s.scalars(A.select(db.SavedFit).where(db.SavedFit.size_id.in_(ids))).all()
def folders(rs): return [(db.SAVED / r.id).exists() for r in rs]
def setup(c, sizes=("S", "M")): _, h = shop(c); p = product(c, h, sizes); check(c, h, p); return h, p, f"/v1/products/{p['id']}"
def go(c, h, u, **k): r = c.post(u + "/preview", json=k, headers=h); assert r.status_code == 202, r.text; worker.main("preview", once=True); return r.json()

def test_creator_result_is_reused(c, seen):
    h, p, u = setup(c); S, M = [z["id"] for z in p["sizes"]]; go(c, h, u, person_id="female", size_id=S); assert seen == [(S, "female")]
    assert go(c, h, u, person_id="female", size_id=S)["status"] == "completed" and len(seen) == 1      # finished at once
    go(c, h, u, person_id="female"); assert seen[1:] == [(M, "female")]                              # only the size that is missing
    c.post(u + "/variants", json=dict(name="Red", colour="#aa0000"), headers=h); c.patch(u, json=dict(title="New name", price_cents=5), headers=h); go(c, h, u, person_id="female"); assert len(seen) == 2      # not part of the fit
    r = rows(p); assert folders(r) == [True] * 2 and not list(db.STORAGE.glob(f"*/{p['id']}/v*/preview/*/size_*")) and not [f for f in db.SAVED.rglob("*") if f.name == "secret.txt"]
def test_editing_one_size_deletes_only_its_fit(c, seen):
    h, p, u = setup(c); S, M = [z["id"] for z in p["sizes"]]; go(c, h, u, person_id="female"); old = {r.size_id: r for r in rows(p)}
    c.patch(f"{u}/sizes/{S}", json=dict(garment_cm=G), headers=h); assert len(rows(p)) == 2      # saved without a change
    c.patch(f"{u}/sizes/{S}", json=dict(garment_cm=dict(G, chest=120)), headers=h); assert [r.size_id for r in rows(p)] == [M] and folders([old[S], old[M]]) == [False, True]
    check(c, h, p); seen.clear(); go(c, h, u, person_id="female"); assert seen == [(S, "female")]
def test_fabric_change_deletes_all(c, seen):
    h, p, u = setup(c); go(c, h, u); r = rows(p); assert len(r) == 4; c.patch(u, json=dict(fabric="woven_nonstretch_v0"), headers=h); assert rows(p) == [] and folders(r) == [False] * 4
def test_everything_that_owns_a_fit_deletes_its_files(c, seen):
    for how in ("sizes", "product", "shop"):
        h, p, u = setup(c, ("M",)); go(c, h, u, person_id="female"); r = rows(p); assert folders(r) == [True]
        assert c.delete(dict(sizes=f"{u}/sizes/{p['sizes'][0]['id']}", product=u, shop="/v1/shop")[how], headers=h).status_code in (200, 204) and rows(p) == [] and folders(r) == [False], how
def test_customer_fit_survives_an_edit_of_another_size_and_goes_with_the_body(c, seen):
    _, h = shop(c); p = selling(c, h, ("S", "M")); u = f"/v1/products/{p['id']}"; q = account(); body_of(q); f = f"{SH}/products/{p['id']}/fit"; q.post(f, json=one(p)); worker.main("preview", once=True); assert len(seen) == 1
    c.patch(f"{u}/sizes/{p['sizes'][1]['id']}", json=dict(garment_cm=dict(G, chest=120)), headers=h); check(c, h, p); c.post(u + "/publish", headers=h)
    r = q.post(f, json=one(p)).json(); worker.main("preview", once=True); assert r["status"] == "completed" and len(seen) == 1 and q.get(f"{f}/size_{p['sizes'][0]['id']}/fitted/fit_phase0.glb").content == b"glTF"
    r = rows(p); assert q.post(SH + "/body", json=dict(build="female", body_cm=dict(P, waist_circumference=70), consent=True, replace=True)).status_code == 201; assert rows(p) == [] and folders(r) == [False]
    worker.main(once=True); q.post(f, json=one(p)); worker.main("preview", once=True); assert len(seen) == 2      # the new body is fitted again
def test_edit_during_a_try_on(c, seen, monkeypatch):      # the finished size is kept only if it was not the one that changed
    f = fake_fit(seen)
    for same in (True, False):
        h, p, u = setup(c); S, M = [z["id"] for z in p["sizes"]]; first = []
        def edit(v, zid, *a):
            r = f(v, zid, *a)
            if not first: first.append(zid); c.patch(f"{u}/sizes/{({S, M} - {zid}).pop() if same else zid}", json=dict(garment_cm=dict(G, chest=121)), headers=h)
            return r
        monkeypatch.setattr(worker, "fit_one", edit); go(c, h, u, person_id="female"); assert [r.size_id for r in rows(p)] == (first if same else [])
def test_failed_simulation_is_tried_again(c, seen, monkeypatch):
    h, p, u = setup(c, ("M",)); good = worker.fit_one; monkeypatch.setattr(worker, "fit_one", lambda *a: 1 / 0); go(c, h, u, person_id="female"); assert [r.status for r in rows(p)] == ["failed"]
    monkeypatch.setattr(worker, "fit_one", good); go(c, h, u, person_id="female"); assert len(seen) == 1 and [r.status for r in rows(p)] == ["low_confidence"]
def test_start_takes_over_old_results_and_cleans_up(c, seen, monkeypatch):
    h, p, u = setup(c); S, M = [z["id"] for z in p["sizes"]]; go(c, h, u, person_id="female", size_id=M); lost = db.SAVED / ("0" * 32); lost.mkdir()
    with db.Session() as s:
        x = s.get(db.Product, p["id"]); v = x.construction_version; d = db.STORAGE / x.tenant_id / x.id / f"v{v}"; fake_fit([])(d, S, None, "male", None, None)
        for ver, b in ((v, "male"), (v - 1, "female")): s.add(db.FitPreview(tenant_id=x.tenant_id, product_id=x.id, size_id=S, version=ver, body=b, status="does_not_fit", reason="sleeves"))
        s.commit()
    fits.tidy(); assert {(r.size_id, r.body) for r in rows(p)} == {(S, "male"), (M, "female")} and not lost.exists() and c.get(f"{u}/preview/male/size_{S}/fit_report.json", headers=h).json()["status"] == "does_not_fit"
    with db.Session() as s: assert not s.scalars(A.select(db.FitPreview)).all()
    r = rows(p); monkeypatch.setattr(fits, "SIM_VERSION", 99); fits.tidy(); assert rows(p) == [] and folders(r) == [False] * 2
def test_soft_body_version_only_concerns_close_garments_on_women(c, seen, monkeypatch):
    ps = [product(c, h := shop(c)[1], ("M",), fabric=f) for f in ("knit_compression_v1", "knit_pique_v1", "woven_nonstretch_v2")]
    def keys():
        with db.Session() as s: return [fits.input_key(p, p.sizes[0], b) for i in ps for p in [s.get(db.Product, i["id"])] for b in ("female", "male")]
    a = keys(); monkeypatch.setattr(fits, "SOFT_VERSION", 2); assert [x != y for x, y in zip(a, keys())] == [True, False, False, False, False, False]
