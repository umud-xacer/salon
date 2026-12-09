"""Xodimlarga ombordan tovar taqsimlash (sql/075): berish, sarf, qaytarish, yetarlilik va kim nimani ko'radi."""
import pytest
from sqlalchemy import text

from app.db.session import api_session
from tests.conftest import add_member, auth_header, create_business


def url(biz, path=""):
    return f"/api/v1/businesses/{biz['id']}/{path}"


@pytest.fixture(scope="module")
def world(client, superadmin):
    biz = create_business(client, superadmin, modules=("booking", "inventory"))
    h = auth_header(biz["owner"])
    p = client.post(url(biz, "products"), headers=h,
                    json={"name": "Soch bo'yog'i", "unit": "dona", "cost_price": 30000, "sale_price": 0,
                          "min_qty": 2, "initial_qty": 10})
    assert p.status_code == 201, p.text
    return {"biz": biz, "product": p.json(), "a": add_member(client, biz, "staff"), "b": add_member(client, biz, "staff"),
            "rec": add_member(client, biz, "receptionist")}


def move(client, w, tokens, kind, qty, member=None, product=None, note=None):
    body = {"kind": kind, "product_id": (product or w["product"])["id"], "qty": qty, "note": note}
    if member is not None:
        body["member_id"] = member["member"]["id"]
    return client.post(url(w["biz"], "staff-stock"), headers=auth_header(tokens), json=body)


def general_qty(client, w):
    r = client.get(url(w["biz"], f"products?q={w['product']['name'][:4]}"), headers=auth_header(w["biz"]["owner"]))
    return next(x for x in r.json() if x["id"] == w["product"]["id"])["current_qty"]


def test_issue_use_return_flow(client, world):
    w, owner = world, world["biz"]["owner"]
    # Ombordan A ga 4 ta, B ga 3 ta
    r = move(client, w, owner, "issue", 4, w["a"], note="Dekabr")
    assert r.status_code == 201, r.text
    assert r.json()["qty"] == 4 and r.json()["issued"] == 4
    assert move(client, w, owner, "issue", 3, w["b"]).status_code == 201
    assert general_qty(client, w) == 3

    # Omborda 3 ta qoldi — 5 ta berib bo'lmaydi
    r = move(client, w, owner, "issue", 5, w["a"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "insufficient_stock"
    assert general_qty(client, w) == 3

    # A o'zi 1 ta sarfladi (member_id bermasdan) — umumiy ombor o'zgarmaydi
    r = move(client, w, w["a"]["tokens"], "usage", 1, note="Mijoz bo'yash")
    assert r.status_code == 201, r.text
    assert r.json()["qty"] == 3 and r.json()["used"] == 1
    assert general_qty(client, w) == 3

    # Qoldiqdan ortiq sarf — rad
    r = move(client, w, w["a"]["tokens"], "usage", 4)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "insufficient_staff_stock"

    # Direktor A dan 2 tasini omborga qaytardi
    r = move(client, w, owner, "return", 2, w["a"])
    assert r.status_code == 201 and r.json()["qty"] == 1 and r.json()["returned"] == 2
    assert general_qty(client, w) == 5
    r = move(client, w, owner, "return", 5, w["a"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "insufficient_staff_stock"

    # A yana 0.5 sarfladi -> 0.5 qoldi (berilganining 20% idan kam — "kam qoldi")
    assert move(client, w, w["a"]["tokens"], "usage", 0.5).json()["is_low"] is True
    # Direktor hammani ko'radi: A da 0.5 (kam qoldi), B da 3 ta
    rows = client.get(url(w["biz"], "staff-stock"), headers=auth_header(owner)).json()
    got = {x["member_id"]: (x["qty"], x["is_low"]) for x in rows}
    assert got == {w["a"]["member"]["id"]: (0.5, True), w["b"]["member"]["id"]: (3, False)}
    low = client.get(url(w["biz"], "staff-stock"), headers=auth_header(owner), params={"low": True}).json()
    assert [x["member_id"] for x in low] == [w["a"]["member"]["id"]]
    by_member = client.get(url(w["biz"], "staff-stock"), headers=auth_header(owner),
                           params={"member_id": w["b"]["member"]["id"]}).json()
    assert [x["qty"] for x in by_member] == [3]

    # Tarix: kim, qancha, izoh
    hist = client.get(url(w["biz"], "staff-stock/moves"), headers=auth_header(owner),
                      params={"member_id": w["a"]["member"]["id"]}).json()
    assert [(x["kind"], x["qty"]) for x in hist] == [("usage", 0.5), ("return", 2), ("usage", 1), ("issue", 4)]
    assert hist[-1]["note"] == "Dekabr" and hist[-1]["created_by_name"]


def test_staff_sees_and_changes_only_own(client, world):
    w = world
    a, b = w["a"]["tokens"], w["b"]["tokens"]
    # Xodim faqat o'zinikini ko'radi (RLS), hatto boshqa xodim filtri bilan ham
    mine = client.get(url(w["biz"], "staff-stock"), headers=auth_header(b)).json()
    assert {x["member_id"] for x in mine} == {w["b"]["member"]["id"]}
    other = client.get(url(w["biz"], "staff-stock"), headers=auth_header(b),
                       params={"member_id": w["a"]["member"]["id"]}).json()
    assert other == []
    hist = client.get(url(w["biz"], "staff-stock/moves"), headers=auth_header(b)).json()
    assert hist and {x["member_id"] for x in hist} == {w["b"]["member"]["id"]}

    # Xodim boshqa xodim nomidan sarf, o'ziga berish va qaytarish qila olmaydi
    assert move(client, w, b, "usage", 1, w["a"]).status_code == 403
    assert move(client, w, b, "issue", 1, w["b"]).status_code == 403
    assert move(client, w, b, "return", 1, w["b"]).status_code == 403
    # Qabulxonada ombor boshqaruvi yo'q — bera olmaydi
    assert move(client, w, w["rec"]["tokens"], "issue", 1, w["b"]).status_code == 403

    # Umumiy ombor xodimga yopiq qoladi
    assert client.get(url(w["biz"], "products"), headers=auth_header(b)).status_code == 403

    # To'g'ridan-to'g'ri SQL bilan ham yozib bo'lmaydi
    with api_session(b["user"]["id"]) as db:
        with pytest.raises(Exception):
            db.execute(text("UPDATE staff_stock SET qty = 999"))
    with api_session(b["user"]["id"]) as db:
        with pytest.raises(Exception):
            db.execute(text("INSERT INTO staff_stock_moves (business_id, member_id, product_id, kind, qty) "
                            "VALUES (:b, :m, :p, 'issue', 5)"),
                       {"b": w["biz"]["id"], "m": w["b"]["member"]["id"], "p": w["product"]["id"]})


def test_other_business_isolated(client, superadmin, world):
    w = world
    other = create_business(client, superadmin, modules=("booking", "inventory"))
    # Boshqa muassasa direktori bu xodimga ham, bu tovarni ham bera olmaydi va hech narsa ko'rmaydi
    r = client.post(url(other, "staff-stock"), headers=auth_header(other["owner"]),
                    json={"kind": "issue", "product_id": w["product"]["id"], "member_id": w["a"]["member"]["id"], "qty": 1})
    assert r.status_code == 404
    assert client.get(url(other, "staff-stock"), headers=auth_header(other["owner"])).json() == []
    assert client.get(url(w["biz"], "staff-stock"), headers=auth_header(other["owner"])).status_code == 403
    # Mijoz-foydalanuvchi ham kira olmaydi
    assert move(client, w, other["owner"], "usage", 1).status_code == 403


def test_validation(client, world):
    w, owner = world, world["biz"]["owner"]
    assert move(client, w, owner, "issue", 0, w["a"]).status_code == 422
    assert move(client, w, owner, "issue", -1, w["a"]).status_code == 422
    r = client.post(url(w["biz"], "staff-stock"), headers=auth_header(owner),
                    json={"kind": "issue", "product_id": w["product"]["id"], "qty": 1})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "member_required"


def test_module_off_blocks_staff_stock(client, superadmin):
    biz = create_business(client, superadmin)              # Ombor moduli yoqilmagan
    staff = add_member(client, biz, "staff")
    assert client.get(url(biz, "staff-stock"), headers=auth_header(staff["tokens"])).status_code == 403
    assert client.get(url(biz, "staff-stock"), headers=auth_header(biz["owner"])).status_code == 403


def test_members_list_for_issue_dialog(client, world):
    w = world
    rows = client.get(url(w["biz"], "staff-stock/members"), headers=auth_header(w["biz"]["owner"])).json()
    assert {w["a"]["member"]["id"], w["b"]["member"]["id"]} <= {r["id"] for r in rows}
    assert client.get(url(w["biz"], "staff-stock/members"), headers=auth_header(w["a"]["tokens"])).status_code == 403
