"""Hisobotlar: pul, bronlar, xizmatlar, xodimlar, mijozlar, kunlik qatorlar, Excel eksport va huquqlar."""
import io
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from tests.conftest import auth_header, create_business
from tests.test_confirm_followup import admin  # noqa: F401  (fixture)
from tests.test_finance import book, confirm, ctx, h, pay, today, url  # noqa: F401  (ctx — fixture)
from tests.test_no_show import move, status


@pytest.fixture()
def biz(client, superadmin):
    return create_business(client, superadmin, modules=("booking", "finance"))


def report(client, biz, f, t, headers=None):
    return client.get(url(biz, "reports"), headers=headers or auth_header(biz["owner"]),
                      params={"date_from": f, "date_to": t})


def test_report_totals(client, biz, ctx, admin):
    owner = auth_header(biz["owner"])
    a = book(client, biz, ctx, "10:00", status="completed")
    b = book(client, biz, ctx, "12:00", status="completed")
    c = book(client, biz, ctx, "14:00", status="confirmed")
    assert client.post(f"/api/v1/appointments/{c['id']}/cancel", headers=owner,
                       json={"reason": "Mijoz kelolmaydi"}).status_code == 200
    # "Kelmadi" endi faqat bron boshlangach (TZ 2026-12-11): bron hozirgi vaqtga suriladi
    ns = book(client, biz, ctx, "16:00", status="confirmed")
    move(admin, ns["id"], -1)
    assert status(client, biz, h(ctx), ns["id"], "no_show").status_code == 200
    price = a["total_price"]
    pay(client, biz, ctx, a, price, "cash")
    second = pay(client, biz, ctx, b, price, "card").json()["payments"][0]
    client.post(url(biz, f"payments/{second['id']}/refund"), headers=owner, json={"reason": "Xato"})
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 7000, "spent_at": today(), "note": "Choy"})

    f, t = today(), str(ctx["day"])                 # bugun (to'lovlar) + ertaga (bronlar)
    r = report(client, biz, f, t)
    assert r.status_code == 200, r.text
    d = r.json()
    m = d["money"]
    assert (m["income"], m["refunds"], m["expenses"]) == (2 * price, price, 7000)
    assert m["net_income"] == price and m["profit"] == price - 7000 and m["prev_profit"] == 0
    assert {x["method"]: (x["income"], x["refunds"]) for x in d["methods"]} == {"cash": (price, 0), "card": (price, price)}
    assert d["expenses_by_category"] == [{"name": "Toifasiz", "amount": 7000}]

    # b ning to'lovi qaytarildi — tasdiq olinadi: summalardan chiqadi, "To'lov kutilmoqda"ga o'tadi (sql/080)
    bk = d["bookings"]
    assert bk["total"] == 4 and bk["completed"] == 1 and bk["by_status"]["cancelled"] == 1
    assert bk["by_status"]["completed"] == 2 and bk["awaiting_payment"] == 1 and bk["awaiting_payment_sum"] == price
    assert bk["by_status"]["no_show"] == 1 and bk["cancel_rate"] == 25.0
    assert bk["completed_revenue"] == price and bk["avg_check"] == price
    assert d["services"] == [{"name": ctx["service"]["name"], "name_ru": None, "count": 1, "revenue": price}]

    (staff,) = d["staff"]
    assert (staff["bookings"], staff["completed"], staff["no_show"], staff["revenue"]) == (3, 1, 1, price)
    assert staff["awaiting_payment"] == 1
    # Har bir bron yangi telefon bilan — 3 ta (bekor qilingan hisobga olinmaydi) yangi mijoz
    assert d["clients"] == {"total": 3, "new": 3, "returning": 0}

    days = {x["date"]: x for x in d["daily"]}
    assert len(d["daily"]) == (date.fromisoformat(t) - date.fromisoformat(f)).days + 1
    assert days[f]["income"] == 2 * price and days[f]["refunds"] == price and days[f]["expenses"] == 7000
    assert days[t]["bookings"] == 2 and days[f]["bookings"] == 1


def test_previous_period_comparison(client, biz, ctx):
    owner = auth_header(biz["owner"])
    yesterday = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 3000, "spent_at": yesterday})
    m = report(client, biz, today(), today()).json()["money"]
    assert m["prev_profit"] == -3000 and m["profit"] == 0


def test_period_validation(client, biz):
    assert report(client, biz, "2026-02-10", "2026-02-01").status_code == 422
    assert report(client, biz, "2025-01-01", "2026-01-02").status_code == 422     # 367 kun
    assert report(client, biz, "2025-01-01", "2026-01-01").status_code == 200     # 366 kun — mumkin


def test_permissions(client, superadmin, biz, ctx):
    master = auth_header(ctx["master"]["tokens"])
    assert report(client, biz, today(), today(), master).status_code == 403
    other = create_business(client, superadmin, modules=("booking", "finance"))
    assert report(client, biz, today(), today(), auth_header(other["owner"])).status_code == 403
    no_finance = create_business(client, superadmin, modules=("booking",))
    assert report(client, no_finance, today(), today()).status_code == 403
    assert client.get(url(biz, "reports"), params={"date_from": today(), "date_to": today()}).status_code == 401


def test_excel_export(client, biz, ctx):
    a = book(client, biz, ctx, "10:00", status="completed")
    pay(client, biz, ctx, a, a["total_price"], "cash")
    # Formula injection: nom '=' bilan boshlansa ham matn bo'lib qolishi kerak
    owner = auth_header(biz["owner"])
    client.post(url(biz, "expense-categories"), headers=owner, json={"name": "=HYPERLINK(\"x\")"})
    cat = client.get(url(biz, "expense-categories"), headers=owner).json()[0]
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 1000, "spent_at": today(), "category_id": cat["id"]})

    r = client.get(url(biz, "reports/export.xlsx"), headers=owner,
                   params={"date_from": today(), "date_to": ctx["day"]})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert f'hisobot_{today()}_{ctx["day"]}.xlsx' in r.headers["content-disposition"]
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Umumiy", "Mijozlar", "Kunlar", "Xizmatlar", "Bo'limlar", "Xodimlar", "Xarajatlar", "To'lovlar"]
    assert wb["Xizmatlar"]["A2"].value == ctx["service"]["name"]
    # Bo'lim kiritilmagan: "Bo'limlar" varag'i "Xizmatlar"ni takrorlamaydi (TZ 2026-12-11)
    assert wb["Bo'limlar"]["A2"].value == "Bo'limlar kiritilmagan" and wb["Bo'limlar"].max_row == 2
    cell = wb["Xarajatlar"]["A2"]
    assert cell.value == '=HYPERLINK("x")' and cell.data_type == "s"
    assert wb["To'lovlar"].max_row == 2


def test_excel_needs_permission(client, biz, ctx):
    r = client.get(url(biz, "reports/export.xlsx"), headers=auth_header(ctx["master"]["tokens"]),
                   params={"date_from": today(), "date_to": today()})
    assert r.status_code == 403


def test_staff_money_breakdown_explains_discount_and_percent(client, biz, ctx, admin):
    """TZ 2026-12-11: "Xizmatlar" 100 000, "Xodimlar" 80 000 — farq (chegirma) va oylik foizi ko'rinsin."""
    from sqlalchemy import text
    owner = auth_header(biz["owner"])
    a = book(client, biz, ctx, "10:00", status="completed")
    b = book(client, biz, ctx, "12:00", status="completed")
    price = a["total_price"]
    with admin.begin() as c:                                   # har bir bronga 10% chegirma
        c.execute(text("UPDATE appointments SET discount = total_price / 10 WHERE id IN (:a, :b)"),
                  {"a": a["id"], "b": b["id"]})
    mid = ctx["master"]["member"]["id"]
    d = report(client, biz, str(ctx["day"]), str(ctx["day"])).json()
    assert d["staff"][0]["revenue"] == 0 and d["staff"][0]["awaiting_payment"] == 2   # to'lov hali tasdiqlanmagan
    for x in (a, b):
        assert confirm(client, biz, ctx, x).status_code == 200
    with admin.begin() as c:                                   # oylik stavkasi: 40%
        c.execute(text("INSERT INTO member_compensation (member_id, business_id, commission_percent) VALUES (:m, :b, 40)"),
                  {"m": mid, "b": biz["id"]})

    d = report(client, biz, str(ctx["day"]), str(ctx["day"])).json()
    (s,) = d["staff"]
    assert (s["gross"], s["discount"], s["revenue"]) == (2 * price, 2 * price // 10, 2 * price - 2 * price // 10)
    assert s["commission_percent"] == 40 and s["commission"] == round(s["revenue"] * 0.4)
    assert d["staff_totals"] == {"services_gross": 2 * price, "house_gross": 0, "gross": 2 * price,
                                 "revenue": s["revenue"]}
    assert sum(x["revenue"] for x in d["services"]) == s["gross"]           # "Xizmatlar" jadvali bilan mos

    # Foiz kiritilmagan — foiz va xodim ulushi berilmaydi, chegirma tafsiloti qoladi
    with admin.begin() as c:
        c.execute(text("UPDATE member_compensation SET commission_percent = 0 WHERE member_id = :m"), {"m": mid})
    s = report(client, biz, str(ctx["day"]), str(ctx["day"])).json()["staff"][0]
    assert s["commission_percent"] is None and s["commission"] is None and s["discount"] == 2 * price // 10

    ws = load_workbook(io.BytesIO(client.get(url(biz, "reports/export.xlsx"), headers=owner,
                                             params={"date_from": str(ctx["day"]), "date_to": str(ctx["day"])}).content))["Xodimlar"]
    head = [c.value for c in ws[1]]
    assert head[9:13] == ["Xizmatlar narxi (chegirmasiz)", "Chegirma", "Oylik foizi, %", "Xodimga (taxminiy)"]
    assert ws.cell(row=2, column=11).value == 2 * price // 10


def test_master_sees_own_earnings_same_formula_as_report(client, superadmin, biz, ctx, admin):
    """Xodim paneli "Shu oy": hisobotdagi tafsilot bilan bir xil raqamlar; faqat o'zini ko'radi (TZ 2026-12-11)."""
    from sqlalchemy import text
    a = book(client, biz, ctx, "10:00", status="completed")
    mid = ctx["master"]["member"]["id"]
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET discount = total_price / 5 WHERE id = :a"), {"a": a["id"]})
        c.execute(text("INSERT INTO member_compensation (member_id, business_id, commission_percent) VALUES (:m, :b, 40)"),
                  {"m": mid, "b": biz["id"]})
    day = str(ctx["day"])
    master = auth_header(ctx["master"]["tokens"])
    r = client.get(url(biz, "my-earnings"), headers=master, params={"date_from": day, "date_to": day})
    assert r.status_code == 200, r.text
    me = r.json()
    (row,) = report(client, biz, day, day).json()["staff"]
    for k in ("gross", "discount", "revenue", "commission_percent", "commission", "completed"):
        assert me[k] == row[k], k
    assert me["gross"] - me["discount"] == me["revenue"] and me["commission"] == round(me["revenue"] * 0.4)

    # Qabulxona — o'z bronlari yo'q: nol; begona — 403; standart davr (joriy oy) ishlaydi
    rec = client.get(url(biz, "my-earnings"), headers=h(ctx), params={"date_from": day, "date_to": day}).json()
    assert (rec["revenue"], rec["commission"]) == (0, None)
    other = create_business(client, superadmin)
    assert client.get(f"/api/v1/businesses/{other['id']}/my-earnings", headers=master).status_code == 403
    assert client.get(url(biz, "my-earnings"), headers=master).status_code == 200
