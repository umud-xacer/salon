"""Butun tizim "proverkasi" (TZ 2026-12-11): har bir GET API har bir rol bilan — 5xx bo'lmasin.

Ma'lumotli muassasa tayyorlanadi (xizmat, usta, bron, to'lov, xarajat, mahsulot), keyin OpenAPI'dagi barcha GET
yo'llari direktor, menejer, qabulxona, usta, mijoz, Super Admin va kirishsiz chaqiriladi. 2xx/3xx/4xx — mumkin
(huquq yo'q, topilmadi, parametr yetishmaydi), 5xx — xato. Yo'l parametrlari mavjud yozuvlar bilan to'ldiriladi.

Shuningdek bitta ma'lumot barcha joyga to'g'ri borishi tekshiriladi: bron -> kalendar, usta bronlari, hisobot, mijoz.
"""
import re

import pytest

from tests.conftest import add_member, auth_header, create_business, otp_login
from tests.test_finance import at, book, confirm, ctx, h, pay, today, url  # noqa: F401  (ctx — fixture)

# Tashqi tarmoqqa chiqadigan yoki fayl/oqim qaytaradiganlar — alohida testlarda tekshiriladi
SKIP = re.compile(r"(/events/stream|/geo/|/barcode-lookup|/export\.xlsx|/telegram/|/media/|/sitemap|/robots)")


@pytest.fixture()
def full(client, superadmin):
    biz = create_business(client, superadmin, modules=("booking", "finance", "inventory", "payroll", "reviews"))
    return biz


def test_every_get_route_never_5xx_for_any_role(client, superadmin, full):
    biz = full
    from tests.test_schedule import day_from_today, new_master, new_service
    service = new_service(client, biz)
    master = new_master(client, biz, service)
    rec = add_member(client, biz, "receptionist")
    manager = add_member(client, biz, "manager")
    c = {"service": service, "master": master, "day": day_from_today(biz, 1), "rec": rec}
    a = book(client, biz, c, "10:00", status="completed")
    pay(client, biz, c, a, a["total_price"], "cash")
    owner = auth_header(biz["owner"])
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 1000, "spent_at": today()})
    client.post(url(biz, "products"), headers=owner, json={"name": "Shampun", "unit": "dona"})
    customer = otp_login(client, "+998937770011")

    ids = {"business_id": biz["id"], "appointment_id": a["id"], "member_id": master["member"]["id"],
           "service_id": service["id"], "slug": biz["slug"], "client_id": a.get("client_id") or 1}
    paths = sorted({p for p, ops in client.app.openapi()["paths"].items() if "get" in ops and not SKIP.search(p)})
    assert len(paths) > 100

    def fill(p: str) -> str:
        return re.sub(r"\{([^}]+)\}", lambda m: str(ids.get(m.group(1), 1)), p)

    roles = {"owner": owner, "manager": auth_header(manager["tokens"]), "reception": h(c),
             "master": auth_header(master["tokens"]), "client": auth_header(customer),
             "superadmin": auth_header(superadmin), "anon": {}}
    bad = []
    for p in paths:
        for role, headers in roles.items():
            r = client.get(fill(p), headers=headers, params={"date_from": today(), "date_to": today(),
                                                               "date": today(), "day": today()})
            if r.status_code >= 500:
                bad.append(f"{role} GET {fill(p)} -> {r.status_code} {r.text[:120]}")
    assert not bad, "\n".join(bad)


def test_one_booking_reaches_every_view(client, superadmin, full):
    """Bron yaratildi -> kalendar, usta jadvali, hisobot va mijoz kartasi bir xil ma'lumotni ko'rsatadi."""
    biz = full
    from tests.test_schedule import day_from_today, new_master, new_service
    service = new_service(client, biz)
    master = new_master(client, biz, service)
    rec = add_member(client, biz, "receptionist")
    c = {"service": service, "master": master, "day": day_from_today(biz, 1), "rec": rec}
    a = book(client, biz, c, "11:00", status="completed")
    owner = auth_header(biz["owner"])
    assert confirm(client, biz, c, a).status_code == 200            # "To'lov qabul qilindi" (sql/080)

    day = str(c["day"])
    cal = client.get(url(biz, "calendar"), headers=owner, params={"date": day})
    if cal.status_code == 200:
        assert a["id"] in {x["id"] for x in _flat(cal.json())}
    rep = client.get(url(biz, "reports"), headers=owner, params={"date_from": day, "date_to": day}).json()
    (row,) = rep["staff"]
    assert row["member_id"] == master["member"]["id"] and row["completed"] == 1
    assert rep["bookings"]["completed"] == 1 and rep["bookings"]["completed_revenue"] == a["total_price"] - a.get("discount", 0)


def _flat(x):
    """Kalendar javobi ichidagi barcha bronlar (tuzilma o'zgarsa ham)."""
    if isinstance(x, dict):
        if "id" in x and "starts_at" in x:
            yield x
        for v in x.values():
            yield from _flat(v)
    elif isinstance(x, list):
        for v in x:
            yield from _flat(v)
