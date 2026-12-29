"""Who a product is for and its shelf in the shop."""
from test_api import A, c, db, product, shop      # c is the client fixture
from test_store import SH, selling

def test_every_kind_has_one_shelf(): assert sorted(k for ks in A.GROUPS.values() for k in ks) == sorted(A.TYPES) and all(t["who"] in ("men", "women", "unisex") for t in A.garment_types())
def test_audience_is_saved_and_keeps_the_product_published(c):
    _, h = shop(c); p = selling(c, h); u = f"/v1/products/{p['id']}"; assert (p["audience"], p["group"]) == ("unisex", "T-shirts")
    q = c.patch(u, json=dict(audience="men"), headers=h).json(); assert q["audience"] == "men" and q["status"] == "published" and q["construction_version"] == p["construction_version"]
    assert next(x for x in c.get(SH + "/products").json() if x["id"] == p["id"])["audience"] == "men" and c.patch(u, json=dict(audience="kids"), headers=h).status_code == 422
    assert c.patch(u, json=dict(title="Other"), headers=h).json()["audience"] == "men"
def test_products_without_an_answer(c):
    _, h = shop(c); new = lambda **k: c.post("/v1/products", json=dict(dict(title="x"), **k), headers=h).json()
    assert [(q["audience"], q["group"]) for q in (new(), new(category="a_line_dress"), new(title="Pique polo shirt", category="polo", fabric="knit_pique_v1"), new(category="a_line_dress", audience="unisex"))] == [("unisex", "T-shirts"), ("women", "Frocks"), ("men", "Shirts"), ("unisex", "Frocks")]
    d = c.post("/v1/designs/linen-shirt", headers=h).json(); assert (d["audience"], d["group"]) == ("men", "Shirts")
