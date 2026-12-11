"""'To'lov qabul qilindi' (TZ 2026-12-11, sql/080): ish yakunlangach to'lov tasdiqlanadi, shundan keyingina
hisobot ("Xizmatlar", "Xodimlar"), xodimning "Shu oy" kartasi va oylik hisobiga tushadi.

Tekshiriladi: yakunlashning o'zi pul yozmaydi; tasdiq qolgan qarzni bitta to'lov qilib yozadi; takroriy va bir
vaqtdagi bosish dublikat bermaydi; kassada to'liq to'lov va oldindan to'lov ham tasdiq beradi; qaytarish tasdiqni oladi;
huquqlar (qabulxonasiz muassasada usta — faqat o'z mijozidan); tasdiq ustunini API to'g'ridan-to'g'ri yoza olmaydi.
"""
import threading

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import api_session
from tests.conftest import auth_header, create_business, new_phone
from tests.test_appointments import at
from tests.test_finance import biz, book, confirm, ctx, h, pay, today, url  # noqa: F401  (fixtures)
from tests.test_schedule import day_from_today, new_master, new_service


def payments(client, biz, ctx, a):
    r = client.get(url(biz, f"appointments/{a['id']}/payments"), headers=h(ctx))
    assert r.status_code == 200, r.text
    return r.json()


def staff_report(client, biz, ctx):
    d = str(ctx["day"])
    r = client.get(url(biz, "reports"), headers=auth_header(biz["owner"]), params={"date_from": d, "date_to": d})
    assert r.status_code == 200, r.text
    return r.json()


def test_completion_alone_records_nothing_then_confirm_records_once(client, biz, ctx):
    a = book(client, biz, ctx, status="completed")
    price = a["total_price"]
    p = payments(client, biz, ctx, a)
    assert (p["status"], p["payment_confirmed_at"], p["paid"], p["due"]) == ("completed", None, 0, price)
    d = staff_report(client, biz, ctx)
    assert d["bookings"]["completed"] == 0 and d["bookings"]["awaiting_payment"] == 1
    assert d["staff"][0]["revenue"] == 0 and d["staff"][0]["awaiting_payment"] == 1

    r = confirm(client, biz, ctx, a, "card")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["payment_confirmed_at"] and (p["paid"], p["due"]) == (price, 0)
    assert [(x["amount"], x["method"]) for x in p["payments"]] == [(price, "card")]

    # Takroriy bosish — yangi to'lov yozilmaydi, summa o'zgarmaydi
    r = confirm(client, biz, ctx, a, "cash")
    assert r.status_code == 200 and len(r.json()["payments"]) == 1 and r.json()["paid"] == price

    d = staff_report(client, biz, ctx)
    assert d["bookings"]["completed"] == 1 and d["bookings"]["completed_revenue"] == price
    assert d["staff"][0]["revenue"] == price and d["staff"][0]["awaiting_payment"] == 0
    # Kassa: bugungi tushum — faqat bitta to'lov
    day = client.get(url(biz, "cash/day"), headers=h(ctx), params={"date": today()}).json()
    assert day["income"] == price and len(day["payments"]) == 1

    # Bron ro'yxatida ham belgi bor (mobil/veb tugmani yashiradi)
    rows = client.get(url(biz, f"appointments?date={ctx['day']}"), headers=h(ctx)).json()
    assert rows[0]["payment_confirmed_at"] is not None


def test_parallel_presses_write_one_payment(client, biz, ctx):
    a = book(client, biz, ctx, status="completed")
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(confirm(client, biz, ctx, a).status_code)) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert codes == [200] * 5
    p = payments(client, biz, ctx, a)
    assert len(p["payments"]) == 1 and p["paid"] == a["total_price"]


def test_confirm_needs_finished_and_payable_booking(client, biz, ctx):
    a = book(client, biz, ctx, status="in_progress")
    r = confirm(client, biz, ctx, a)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_finished"
    assert payments(client, biz, ctx, a)["payments"] == []

    c = book(client, biz, ctx, "12:00", status="confirmed")
    owner = auth_header(biz["owner"])
    assert client.post(f"/api/v1/appointments/{c['id']}/cancel", headers=owner, json={"reason": "Mijoz kelolmaydi"}).status_code == 200
    r = confirm(client, biz, ctx, c)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_payable"

    r = client.post(url(biz, f"appointments/{a['id']}/payment-received"), headers=h(ctx), json={"method": "bonus"})
    assert r.status_code == 422


def test_partial_then_confirm_pays_only_the_rest(client, biz, ctx):
    a = book(client, biz, ctx, status="in_progress")
    price = a["total_price"]
    assert pay(client, biz, ctx, a, price // 2).status_code == 201       # oldindan qisman
    r = client.patch(url(biz, f"appointments/{a['id']}/status"), headers=h(ctx), json={"status": "completed"})
    assert r.json()["payment_confirmed_at"] is None                       # qarz bor — tasdiq yo'q
    p = confirm(client, biz, ctx, a, "click").json()
    assert [x["amount"] for x in p["payments"]] == [price // 2, price - price // 2] and p["due"] == 0


def test_full_prepayment_confirms_on_completion_and_cash_desk_confirms(client, biz, ctx):
    # Oldindan to'liq to'langan — yakunlashda tasdiq avtomatik (pul allaqachon qo'lda qabul qilingan)
    a = book(client, biz, ctx, status="in_progress")
    assert pay(client, biz, ctx, a, a["total_price"]).status_code == 201
    r = client.patch(url(biz, f"appointments/{a['id']}/status"), headers=h(ctx), json={"status": "completed"})
    assert r.json()["payment_confirmed_at"] is not None
    # Yakunlangan bronga kassada to'liq to'lov — ham tasdiq
    b = book(client, biz, ctx, "12:00", status="completed")
    assert pay(client, biz, ctx, b, b["total_price"]).status_code == 201
    assert payments(client, biz, ctx, b)["payment_confirmed_at"] is not None
    assert staff_report(client, biz, ctx)["staff"][0]["revenue"] == a["total_price"] + b["total_price"]


def test_refund_removes_confirmation_and_allows_new_one(client, biz, ctx):
    a = book(client, biz, ctx, status="completed")
    paid = confirm(client, biz, ctx, a).json()["payments"][0]
    r = client.post(url(biz, f"payments/{paid['id']}/refund"), headers=auth_header(biz["owner"]), json={"reason": "Xato kiritildi"})
    assert r.status_code == 200, r.text
    p = payments(client, biz, ctx, a)
    assert p["payment_confirmed_at"] is None and p["due"] == a["total_price"]
    assert staff_report(client, biz, ctx)["staff"][0]["revenue"] == 0
    p = confirm(client, biz, ctx, a).json()
    assert p["payment_confirmed_at"] and len(p["payments"]) == 2 and p["paid"] == a["total_price"]


def test_my_earnings_waits_for_confirmation(client, biz, ctx):
    a = book(client, biz, ctx, status="completed")
    mine = auth_header(ctx["master"]["tokens"])
    d = str(ctx["day"])
    e = client.get(url(biz, "my-earnings"), headers=mine, params={"date_from": d, "date_to": d}).json()
    assert (e["completed"], e["awaiting_payment"], e["revenue"]) == (0, 1, 0)
    confirm(client, biz, ctx, a)
    e = client.get(url(biz, "my-earnings"), headers=mine, params={"date_from": d, "date_to": d}).json()
    assert (e["completed"], e["awaiting_payment"], e["revenue"]) == (1, 0, a["total_price"])


def test_staff_permissions(client, superadmin, biz, ctx):
    # Qabulxona bor muassasada usta to'lov tasdiqlay olmaydi
    a = book(client, biz, ctx, status="completed")
    r = confirm(client, biz, ctx, a, headers=auth_header(ctx["master"]["tokens"]))
    assert r.status_code == 403

    # Qabulxonasiz: usta faqat o'z mijozidan
    solo = create_business(client, superadmin, modules=("booking", "finance"))
    service = new_service(client, solo, duration=60)
    m1, m2 = new_master(client, solo, service), new_master(client, solo, service)
    day = day_from_today(solo, 1)
    mine = auth_header(m1["tokens"])
    own = client.post(url(solo, "reception/appointments"), headers=mine, json={
        "service_id": service["id"], "member_id": m1["member"]["id"], "starts_at": at(day, "10:00"),
        "client_name": "Mijoz Sinov", "client_phone": new_phone()}).json()
    other = client.post(url(solo, "reception/appointments"), headers=auth_header(solo["owner"]), json={
        "service_id": service["id"], "member_id": m2["member"]["id"], "starts_at": at(day, "10:00"),
        "client_name": "Boshqa Mijoz", "client_phone": new_phone()}).json()
    for x, tokens in ((own, m1["tokens"]), (other, m2["tokens"])):
        for st in ("in_progress", "completed"):
            r = client.patch(url(solo, f"appointments/{x['id']}/status"), headers=auth_header(tokens), json={"status": st})
            assert r.status_code == 200, r.text
    r = client.post(url(solo, f"appointments/{own['id']}/payment-received"), headers=mine, json={"method": "cash"})
    assert r.status_code == 200, r.text
    assert r.json()["payment_confirmed_at"] and r.json()["payments"][0]["received_by_name"]
    r = client.post(url(solo, f"appointments/{other['id']}/payment-received"), headers=mine, json={"method": "cash"})
    assert r.status_code in (403, 404)


def test_db_blocks_direct_confirmation(client, biz, ctx):
    """Tasdiq ustunini hatto direktor ham to'g'ridan-to'g'ri qo'ya olmaydi — faqat app.confirm_payment orqali."""
    a = book(client, biz, ctx, status="completed")
    db = api_session(biz["owner"]["user"]["id"])
    try:
        with pytest.raises(DBAPIError) as e:
            db.execute(text(f"UPDATE appointments SET payment_confirmed_at = now() WHERE id = {a['id']}"))
        assert e.value.orig.sqlstate == "42501"
        db.rollback()
    finally:
        db.close()
    assert payments(client, biz, ctx, a)["payment_confirmed_at"] is None
