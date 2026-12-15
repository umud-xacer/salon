"""Diagnostikada topilgan bo'shliqlar: testda chaqirilmagan yoki faqat xato yo'li sinalgan 8 ta endpoint.

Har biri uchun: muvaffaqiyatli holat + javob maydonlari, ruxsat yo'qligi (403), boshqa muassasa izolyatsiyasi (404/403).
"""
import pytest

from tests.conftest import add_member, auth_header, create_business, new_phone
from tests.test_billing import billing_keys, order  # noqa: F401  (autouse fixture: to'lov kalitlari)
from tests.test_forms import TEMPLATE, new_client, png
from tests.test_reception_mode import url
from tests.test_resources import book, resource
from tests.test_schedule import day_from_today, new_master, new_service


@pytest.fixture()
def two(client, superadmin):
    a = create_business(client, superadmin)
    b = create_business(client, superadmin)
    return a, b, add_member(client, a, "staff")


def H(who):
    return auth_header(who)


# ─── Promokod: PUT / DELETE; promo-qoida: DELETE ─────────────────────────────────────────────────
def test_promo_code_update_and_delete(client, two):
    a, b, staff = two
    r = client.post(url(a, "promo-codes"), headers=H(a["owner"]), json={"code": f"P{new_phone()[-6:]}", "title": "Eski", "percent": 10})
    assert r.status_code == 201, r.text
    c = r.json()
    body = {"code": c["code"], "title": "Yangi nom", "percent": 25, "max_uses": 5, "is_public": True, "is_active": False}

    up = client.put(url(a, f"promo-codes/{c['id']}"), headers=H(a["owner"]), json=body)
    assert up.status_code == 200, up.text
    j = up.json()
    assert (j["id"], j["title"], j["percent"], j["max_uses"], j["is_public"], j["is_active"]) == \
           (c["id"], "Yangi nom", 25, 5, True, False)
    assert {"code", "valid_from", "valid_to", "first_visit_only"} <= j.keys()

    # Ruxsat yo'q: usta; boshqa muassasa direktori — begona URL va o'z URL'i orqali begona id
    assert client.put(url(a, f"promo-codes/{c['id']}"), headers=H(staff["tokens"]), json=body).status_code == 403
    assert client.put(url(a, f"promo-codes/{c['id']}"), headers=H(b["owner"]), json=body).status_code == 403
    assert client.put(url(b, f"promo-codes/{c['id']}"), headers=H(b["owner"]), json=body).status_code == 404
    assert client.delete(url(b, f"promo-codes/{c['id']}"), headers=H(b["owner"])).status_code == 404
    assert client.delete(url(a, f"promo-codes/{c['id']}"), headers=H(staff["tokens"])).status_code == 403
    assert client.get(url(a, "promo-codes"), headers=H(a["owner"])).json()[0]["title"] == "Yangi nom"   # o'zgarmadi

    assert client.delete(url(a, f"promo-codes/{c['id']}"), headers=H(a["owner"])).status_code == 204
    assert client.get(url(a, "promo-codes"), headers=H(a["owner"])).json() == []
    assert client.delete(url(a, f"promo-codes/{c['id']}"), headers=H(a["owner"])).status_code == 404   # qayta
    assert client.put(url(a, f"promo-codes/{c['id']}"), headers=H(a["owner"]), json=body).status_code == 404


def test_promo_rule_delete(client, two):
    a, b, staff = two
    r = client.post(url(a, "promo-rules"), headers=H(a["owner"]), json={
        "title": "Ertalab", "percent": 20, "weekdays": [1, 2, 3], "time_from": "10:00", "time_to": "12:00"})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert client.delete(url(a, f"promo-rules/{rid}"), headers=H(staff["tokens"])).status_code == 403
    assert client.delete(url(a, f"promo-rules/{rid}"), headers=H(b["owner"])).status_code == 403
    assert client.delete(url(b, f"promo-rules/{rid}"), headers=H(b["owner"])).status_code == 404
    assert len(client.get(url(a, "promo-rules"), headers=H(a["owner"])).json()) == 1
    assert client.delete(url(a, f"promo-rules/{rid}"), headers=H(a["owner"])).status_code == 204
    assert client.get(url(a, "promo-rules"), headers=H(a["owner"])).json() == []
    assert client.delete(url(a, f"promo-rules/{rid}"), headers=H(a["owner"])).status_code == 404


# ─── Anketa shabloni va mijoz fayli: DELETE ──────────────────────────────────────────────────────
def test_form_template_delete_keeps_filled_forms(client, two):
    a, b, staff = two
    t = client.post(url(a, "forms"), headers=H(a["owner"]), json=TEMPLATE).json()
    c = new_client(client, a)
    fields = {f["label"]: f["id"] for f in t["fields"]}
    s = client.post(url(a, f"clients/{c['id']}/forms"), headers=H(a["owner"]), json={
        "template_id": t["id"], "answers": {fields["Shikoyat"]: "Tish og'rig'i", fields["Allergiya bormi?"]: False}})
    assert s.status_code == 201, s.text

    assert client.delete(url(a, f"forms/{t['id']}"), headers=H(staff["tokens"])).status_code == 403
    assert client.delete(url(a, f"forms/{t['id']}"), headers=H(b["owner"])).status_code == 403
    assert client.delete(url(b, f"forms/{t['id']}"), headers=H(b["owner"])).status_code == 404

    assert client.delete(url(a, f"forms/{t['id']}"), headers=H(a["owner"])).status_code == 204
    assert all(x["id"] != t["id"] for x in client.get(url(a, "forms"), headers=H(a["owner"])).json())
    subs = client.get(url(a, f"clients/{c['id']}/forms"), headers=H(a["owner"])).json()
    assert [x["id"] for x in subs] == [s.json()["id"]]                  # to'ldirilgan anketa o'chmadi
    assert client.delete(url(a, f"forms/{t['id']}"), headers=H(a["owner"])).status_code == 404


def test_client_file_delete(client, two):
    a, b, staff = two
    c = new_client(client, a)
    base = url(a, f"clients/{c['id']}/files")
    up = client.post(base, headers=H(a["owner"]), files={"file": ("x.png", png(), "image/png")}, data={"caption": "Oldin"})
    assert up.status_code == 201, up.text
    f = up.json()
    assert f["caption"] == "Oldin" and f["kind"] == "photo" and f["submission_id"] is None and "created_at" in f

    assert client.delete(f"{base}/{f['id']}", headers=H(staff["tokens"])).status_code == 403
    assert client.delete(f"{base}/{f['id']}", headers=H(b["owner"])).status_code == 403
    assert client.delete(url(b, f"clients/{c['id']}/files/{f['id']}"), headers=H(b["owner"])).status_code == 404
    assert client.delete(f"{base}/{f['id']}").status_code == 401
    assert client.get(f"{base}/{f['id']}", headers=H(a["owner"])).status_code == 200            # hali joyida

    assert client.delete(f"{base}/{f['id']}", headers=H(a["owner"])).status_code == 204
    assert client.get(f"{base}/{f['id']}", headers=H(a["owner"])).status_code == 404
    assert client.get(base, headers=H(a["owner"])).json() == []
    assert client.delete(f"{base}/{f['id']}", headers=H(a["owner"])).status_code == 404


# ─── Xona/jihoz: bronga biriktirish va o'chirish ─────────────────────────────────────────────────
@pytest.fixture()
def rctx(client, two):
    a, b, staff = two
    s = new_service(client, a, duration=60)
    return {"a": a, "b": b, "staff": staff, "service": s, "m1": new_master(client, a, s), "m2": new_master(client, a, s),
            "day": day_from_today(a, 2)}


def test_assign_resource_success(client, rctx):
    a, b, staff = rctx["a"], rctx["b"], rctx["staff"]
    c1 = resource(client, a, name="1-kreslo", service_ids=[rctx["service"]["id"]])
    c2 = resource(client, a, name="2-kreslo", service_ids=[rctx["service"]["id"]])
    bk = book(client, a, rctx, "m1", "10:00")
    assert bk.status_code == 201, bk.text
    bk = bk.json()
    assert bk["resource_id"] == c1["id"]

    path = f"appointments/{bk['id']}/resource"
    r = client.put(url(a, path), headers=H(a["owner"]), json={"resource_id": c2["id"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["id"] == bk["id"] and j["resource_id"] == c2["id"] and j["starts_at"] == bk["starts_at"]
    assert j["status"] == bk["status"]

    assert client.put(url(a, path), headers=H(staff["tokens"]), json={"resource_id": c1["id"]}).status_code == 403
    assert client.put(url(a, path), headers=H(b["owner"]), json={"resource_id": c1["id"]}).status_code == 403
    assert client.put(url(b, path), headers=H(b["owner"]), json={"resource_id": c1["id"]}).status_code == 404
    # Boshqa muassasaning kreslosi — topilmaydi
    foreign = resource(client, b, name="Begona")
    assert client.put(url(a, path), headers=H(a["owner"]), json={"resource_id": foreign["id"]}).status_code in (404, 409)
    assert client.get(url(a, "resources"), headers=H(a["owner"])).status_code == 200


def test_delete_resource(client, rctx):
    a, b, staff = rctx["a"], rctx["b"], rctx["staff"]
    busy = resource(client, a, name="Band kreslo", service_ids=[rctx["service"]["id"]])
    free = resource(client, a, name="Bo'sh xona", kind="room")
    assert book(client, a, rctx, "m1", "10:00").json()["resource_id"] == busy["id"]

    r = client.delete(url(a, f"resources/{busy['id']}"), headers=H(a["owner"]))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "resource_in_use"      # kelgusi bron bor
    assert client.delete(url(a, f"resources/{free['id']}"), headers=H(staff["tokens"])).status_code == 403
    assert client.delete(url(a, f"resources/{free['id']}"), headers=H(b["owner"])).status_code == 403
    assert client.delete(url(b, f"resources/{free['id']}"), headers=H(b["owner"])).status_code == 404

    assert client.delete(url(a, f"resources/{free['id']}"), headers=H(a["owner"])).status_code == 204
    left = [x["id"] for x in client.get(url(a, "resources"), headers=H(a["owner"])).json()]
    assert left == [busy["id"]]
    assert client.delete(url(a, f"resources/{free['id']}"), headers=H(a["owner"])).status_code == 404


# ─── Billing buyurtmasini ko'rish ────────────────────────────────────────────────────────────────
def test_get_billing_order(client, two):
    a, b, staff = two
    o = order(client, a, months=1, provider="click")
    path = f"/api/v1/businesses/{a['id']}/billing/orders/{o['id']}"
    r = client.get(path, headers=H(a["owner"]))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["id"] == o["id"] and j["provider"] == "click" and j["months"] == 1 and j["status"] == "created"
    assert j["amount"] == o["amount"] > 0 and j["paid_at"] is None and "pay_url" not in j
    assert {"kind", "created_at"} <= j.keys()

    assert client.get(path, headers=H(staff["tokens"])).status_code == 403
    assert client.get(path, headers=H(b["owner"])).status_code == 403
    assert client.get(path).status_code == 401
    assert client.get(f"/api/v1/businesses/{b['id']}/billing/orders/{o['id']}", headers=H(b["owner"])).status_code == 404
