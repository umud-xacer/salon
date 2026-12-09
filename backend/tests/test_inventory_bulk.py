"""Omborga ommaviy qo'shish, tayyor ro'yxat va birliklarni bir xillashtirish."""
from tests.conftest import add_member, auth_header, create_business

API = "/api/v1"


def _biz(client, superadmin, **kw):
    return create_business(client, superadmin, modules=("booking", "inventory"), **kw)


def _bulk(client, biz, items, actor=None):
    return client.post(f"{API}/businesses/{biz['id']}/products/bulk", headers=auth_header(actor or biz["owner"]),
                       json={"items": items})


def test_bulk_creates_valid_rows_and_reports_bad_ones(client, superadmin):
    biz = _biz(client, superadmin)
    r = _bulk(client, biz, [
        {"name": "Shpris 5 ml", "unit": "шт", "initial_qty": 100, "cost_price": 900, "min_qty": 20},
        {"name": "  shpris   5 ML ", "unit": "dona"},                    # takror (bo'shliq/registr farqi)
        {"name": "Lidokain 10% sprey", "unit": "флакон", "cost_price": -5},   # manfiy narx
        {"name": "X"},                                                    # juda qisqa nom
        {"name": "Paxta", "unit": "гр", "initial_qty": "250.5"},
        {"name": "Bint", "barcode": "4780001112223"},
        {"name": "Bint 2", "barcode": "4780001112223"},                   # shtrix-kod takrori
    ])
    assert r.status_code == 200, r.text
    d = r.json()
    assert (d["created"], d["duplicates"], d["invalid"]) == (3, 1, 3)
    st = [x["status"] for x in d["rows"]]
    assert st == ["created", "duplicate", "invalid", "invalid", "created", "created", "invalid"]
    assert "Tan narxi" in d["rows"][2]["message"]

    products = {p["name"]: p for p in client.get(f"{API}/businesses/{biz['id']}/products",
                                                    headers=auth_header(biz["owner"])).json()}
    assert products["Shpris 5 ml"]["unit"] == "dona" and products["Shpris 5 ml"]["current_qty"] == 100
    assert products["Paxta"]["unit"] == "g" and products["Paxta"]["current_qty"] == 250.5
    # Qoldiq harakat orqali: kirim yozilgan
    moves = client.get(f"{API}/businesses/{biz['id']}/stock-movements", headers=auth_header(biz["owner"])).json()
    assert sorted(m["product_name"] for m in moves if m["type"] == "purchase") == ["Paxta", "Shpris 5 ml"]

    # Qayta yuborilsa — hammasi takror, hech narsa ikkilanmaydi
    again = _bulk(client, biz, [{"name": "SHPRIS 5 ml"}, {"name": "paxta"}]).json()
    assert (again["created"], again["duplicates"]) == (0, 2)


def test_single_create_blocks_spacing_duplicate(client, superadmin):
    biz = _biz(client, superadmin)
    h = auth_header(biz["owner"])
    assert client.post(f"{API}/businesses/{biz['id']}/products", headers=h, json={"name": "Niqob", "unit": "ШТ"}).json()["unit"] == "dona"
    r = client.post(f"{API}/businesses/{biz['id']}/products", headers=h, json={"name": " niqob "})
    assert r.status_code == 409


def test_bulk_permissions_and_isolation(client, superadmin):
    a, b = _biz(client, superadmin), _biz(client, superadmin)
    staff = add_member(client, a, "staff")
    assert _bulk(client, a, [{"name": "Paxta"}], actor=staff["tokens"]).status_code == 403
    # Boshqa muassasa direktori A ga yoza olmaydi
    assert _bulk(client, a, [{"name": "Paxta"}], actor=b["owner"]).status_code == 403
    # Bir xil nom turli muassasada — mustaqil
    assert _bulk(client, a, [{"name": "Paxta"}]).json()["created"] == 1
    assert _bulk(client, b, [{"name": "Paxta"}]).json()["created"] == 1
    assert client.post(f"{API}/businesses/{a['id']}/products/bulk", headers=auth_header(a["owner"]),
                       json={"items": [{"name": f"P{i}"} for i in range(501)]}).status_code == 422


def test_templates_follow_business_type(client, superadmin):
    cats = client.get(f"{API}/catalog/categories").json()
    ent = next(c["id"] for c in cats if c["slug"] == "ent")
    biz = _biz(client, superadmin, category_id=ent)
    h = auth_header(biz["owner"])
    r = client.get(f"{API}/businesses/{biz['id']}/products/templates", headers=h)
    assert r.status_code == 200
    rows = r.json()
    assert any(x["category"] == "LOR asboblari" for x in rows) and all(not x["exists"] for x in rows)
    first = rows[0]
    assert _bulk(client, biz, [{k: first[k] for k in ("name", "category", "unit", "min_qty")}]).json()["created"] == 1
    again = client.get(f"{API}/businesses/{biz['id']}/products/templates", headers=h).json()
    assert next(x for x in again if x["name"] == first["name"])["exists"] is True
    cats = client.get(f"{API}/businesses/{biz['id']}/products/categories", headers=h).json()
    assert cats == [first["category"]]
