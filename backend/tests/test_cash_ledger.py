"""Kassa: har mijoz bo'yicha hisob, chegirma/bonus, ko'chadan kelgan mijoz (sql/092)."""
import io
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from openpyxl import load_workbook
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import api_session
from tests.conftest import add_member, auth_header, create_business, new_phone
from tests.test_finance import biz, book, confirm, ctx, h, pay, today, url  # noqa: F401
from tests.test_schedule import new_service


def sql(q, **p):
    eng = create_engine(get_settings().migration_database_url)
    with eng.begin() as c:
        r = c.execute(text(q), p)
        out = r.fetchall() if r.returns_rows else None
    eng.dispose()
    return out


def period(client, biz, headers, f=None, t=None):
    r = client.get(url(biz, "cash/period"), headers=headers, params={"date_from": f or today(), "date_to": t or f or today()})
    assert r.status_code == 200, r.text
    return r.json()


def walk_in(client, biz, ctx, headers=None, **over):
    body = {"key": str(uuid.uuid4()), "member_id": ctx["master"]["member"]["id"], "service_ids": [ctx["service"]["id"]],
            "expected_price": ctx["service"]["price"], "method": "cash", **over}
    return client.post(url(biz, "cash/walk-in"), headers=headers or h(ctx), json=body)


def test_nameless_walk_in_is_recorded_paid_and_counted(client, biz, ctx):
    price = ctx["service"]["price"]
    for _ in range(2):                                     # usta "band" bo'lsa ham yoziladi: xizmat allaqachon bo'lgan
        r = walk_in(client, biz, ctx, discount=5000, bonus=2000)
        assert r.status_code == 201, r.text
    a = r.json()
    assert (a["price"], a["discount"], a["bonus"], a["total"]) == (price, 5000, 2000, price - 7000)
    assert a["due"] == 0 and a["paid"] == price - 7000 and a["payment_confirmed_at"] and a["status"] == "completed"

    d = period(client, biz, h(ctx))
    assert d["totals"] == {"visits": 2, "walk_ins": 2, "price": 2 * price, "discount": 10000, "bonus": 4000,
                           "paid": 2 * (price - 7000), "due": 0, "debtors": 0}
    assert d["income"] == d["totals"]["paid"]
    v = d["visits"][0]
    assert v["nameless"] and v["source"] == "walk_in" and v["methods"] == ["cash"] and v["services"] == [ctx["service"]["name"]]
    # Ismsizlar uchun bitta umumiy yozuv; mijozlar ro'yxatini to'ldirmaydi, hisobotda esa har biri alohida
    assert sql("SELECT count(*) FROM business_clients WHERE business_id = :b", b=biz["id"])[0][0] == 1
    assert client.get(url(biz, "clients"), headers=h(ctx)).json() == []
    rep = client.get(url(biz, "reports"), headers=auth_header(biz["owner"]), params={"date_from": today(), "date_to": today()}).json()
    assert rep["clients"] == {"total": 2, "new": 2, "returning": 0}
    assert rep["ledger"] == d["totals"] and rep["bookings"]["completed_revenue"] == d["totals"]["paid"]


def test_named_walk_in_joins_existing_client(client, biz, ctx):
    phone = new_phone()
    assert walk_in(client, biz, ctx, client_name="Aziz Karimov", client_phone=phone).status_code == 201
    assert walk_in(client, biz, ctx, client_phone=phone).status_code == 201
    rows = client.get(url(biz, "clients"), headers=h(ctx)).json()
    assert [(c["full_name"], c["visits"]) for c in rows] == [("Aziz Karimov", 2)]


def test_same_key_never_writes_twice(client, biz, ctx):
    key = str(uuid.uuid4())
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda _: walk_in(client, biz, ctx, key=key), range(4)))
    assert {r.status_code for r in rs} == {201} and len({r.json()["appointment_id"] for r in rs}) == 1
    assert len(period(client, biz, h(ctx))["payments"]) == 1


def test_walk_in_on_credit_then_paid(client, biz, ctx):
    a = walk_in(client, biz, ctx, method=None).json()
    price = ctx["service"]["price"]
    assert a["due"] == price and a["payment_confirmed_at"] is None
    t = period(client, biz, h(ctx))["totals"]
    assert t["due"] == price and t["debtors"] == 1 and t["paid"] == 0
    assert confirm(client, biz, ctx, {"id": a["appointment_id"]}, "card").json()["due"] == 0
    assert period(client, biz, h(ctx))["totals"]["debtors"] == 0


def test_free_visit_and_several_services(client, biz, ctx):
    other = new_service(client, biz, duration=30)
    both = ctx["service"]["price"] + other["price"]
    r = walk_in(client, biz, ctx, service_ids=[ctx["service"]["id"], other["id"]], expected_price=both, bonus=both, method=None)
    assert r.status_code == 201, r.text
    assert r.json()["payments"] == [] and r.json()["payment_confirmed_at"] and r.json()["bonus"] == both
    assert len(period(client, biz, h(ctx))["visits"][0]["services"]) == 2


def test_walk_in_rejections(client, superadmin, biz, ctx):
    price = ctx["service"]["price"]
    assert walk_in(client, biz, ctx, expected_price=price - 1).json()["detail"]["code"] == "price_changed"
    assert walk_in(client, biz, ctx, discount=price, bonus=1).json()["detail"]["code"] == "discount_too_big"
    assert walk_in(client, biz, ctx, discount=-1).status_code == 422
    assert walk_in(client, biz, ctx, service_ids=[ctx["service"]["id"]] * 2, expected_price=price).status_code == 409
    other = create_business(client, superadmin, modules=("booking", "finance"))
    foreign = new_service(client, other, duration=30)
    assert walk_in(client, biz, ctx, service_ids=[foreign["id"]], expected_price=foreign["price"]).status_code == 404
    assert walk_in(client, biz, ctx, member_id=other["owner_member_id"]).status_code == 404
    assert walk_in(client, biz, ctx, headers=auth_header(ctx["master"]["tokens"])).status_code == 403
    assert walk_in(client, biz, ctx, headers=auth_header(other["owner"])).status_code in (403, 404)
    assert period(client, biz, h(ctx))["totals"]["visits"] == 0


def test_discount_and_bonus_on_a_booking(client, biz, ctx):
    a = book(client, biz, ctx)
    price, put = ctx["service"]["price"], lambda d, n, who=None: client.put(
        url(biz, f"appointments/{a['id']}/discount"), headers=who or h(ctx), json={"discount": d, "bonus": n})
    assert put(1000, 0, auth_header(ctx["master"]["tokens"])).status_code == 403
    r = put(10000, 3000)
    assert r.status_code == 200 and r.json()["due"] == price - 13000 and r.json()["bonus"] == 3000
    assert pay(client, biz, ctx, a, price - 13000).status_code == 201
    assert put(10001, 3000).json()["detail"]["code"] == "discount_too_big"      # to'langan puldan pastga tushmaydi
    assert put(5000, 3000).json()["due"] == 5000                                # kamaytirsa — qarz qaytadi
    client.patch(url(biz, f"appointments/{a['id']}/status"), headers=h(ctx), json={"status": "completed"})
    assert confirm(client, biz, ctx, a).json()["payment_confirmed_at"]
    assert put(0, 0).json()["detail"]["code"] == "discount_locked"
    changes = sql("SELECT changes FROM audit_logs WHERE entity_id = :a AND action = 'discount' ORDER BY id", a=a["id"])
    assert [c[0] for c in changes] == [{"discount": [0, 10000], "bonus": [0, 3000]}, {"discount": [10000, 5000], "bonus": [3000, 3000]}]
    # Ertangi bron: bugungi mijozlar hisobida yo'q, lekin bugun olingan pul kassada bor
    d = period(client, biz, h(ctx))
    assert d["totals"]["visits"] == 0 and d["income"] == price - 8000
    v = period(client, biz, h(ctx), ctx["day"].isoformat() if hasattr(ctx["day"], "isoformat") else ctx["day"])["visits"][0]
    assert (v["price"], v["discount"], v["bonus"], v["paid"], v["due"]) == (price, 5000, 3000, price - 8000, 0)


def test_loyalty_discount_is_a_bonus_and_never_exceeds_discount(client, biz, ctx):
    a = book(client, biz, ctx)
    sql("""INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status, total_price, discount, discount_source)
           SELECT business_id, client_id, member_id, now(), now() + interval '1 hour', 'completed', 50000, 10000, 'loyalty'
             FROM appointments WHERE id = :a""", a=a["id"])
    t = period(client, biz, h(ctx))["totals"]
    assert (t["bonus"], t["discount"], t["due"]) == (10000, 0, 40000)
    sql("UPDATE appointments SET discount = 4000 WHERE business_id = :b AND discount_source = 'loyalty'", b=biz["id"])
    assert period(client, biz, h(ctx))["totals"]["bonus"] == 4000


def test_period_limits_expenses_and_isolation(client, superadmin, biz, ctx):
    walk_in(client, biz, ctx)
    owner = auth_header(biz["owner"])
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 7000, "spent_at": today()})
    d = period(client, biz, owner)
    assert d["expenses"] == 7000 and d["net"] == d["income"] - 7000
    r = client.get(url(biz, "cash/period"), headers=owner, params={"date_from": "2026-01-01", "date_to": "2026-03-01"})
    assert r.status_code == 422
    other = create_business(client, superadmin, modules=("booking", "finance"))
    assert client.get(url(biz, "cash/period"), headers=auth_header(other["owner"]),
                      params={"date_from": today(), "date_to": today()}).status_code in (403, 404)
    with api_session(ctx["rec"]["tokens"]["user"]["id"]) as db, pytest.raises(DBAPIError):
        db.execute(text("UPDATE appointments SET discount = 500, bonus_amount = 500 WHERE business_id = :b"), {"b": biz["id"]})


def test_excel_has_a_client_sheet(client, biz, ctx):
    walk_in(client, biz, ctx, client_name="=2+2", discount=1000)
    r = client.get(url(biz, "reports/export.xlsx"), headers=auth_header(biz["owner"]), params={"date_from": today(), "date_to": today()})
    ws = load_workbook(io.BytesIO(r.content))["Mijozlar"]
    row = [c.value for c in ws[2]]
    assert row[1] == "=2+2" and ws["B2"].data_type == "s" and row[5:10] == [ctx["service"]["price"], 1000, 0, ctx["service"]["price"] - 1000, 0]


def test_custom_price_reaches_the_form(client, biz, ctx):
    m, s = ctx["master"]["member"]["id"], ctx["service"]["id"]
    sql("UPDATE member_services SET custom_price = 77000 WHERE member_id = :m AND service_id = :s", m=m, s=s)
    staff = client.get(url(biz, "reception/options"), headers=h(ctx)).json()["staff"]
    assert next(x for x in staff if x["id"] == m)["prices"] == {str(s): 77000}
    assert walk_in(client, biz, ctx, expected_price=77000).json()["price"] == 77000
