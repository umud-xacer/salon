"""Bron kartochkasida "Bekor qilish" (sql/094, TZ 2026-12-15).

- usta o'z bronini (pending yoki confirmed) bekor qila oladi; mijozga "Bron bekor qilindi" xabari boradi;
- boshqa ustaning bronini, boshlangan yoki allaqachon bekor qilingan bronni — yo'q;
- ishdan bo'shatilgan usta — yo'q; qabulxona/direktor va mijozning o'zi — avvalgidek.
"""
from sqlalchemy import text

from tests.conftest import auth_header
from tests.test_confirm_followup import admin, confirm, notes, outbox, scenario  # noqa: F401  (fixture)
from tests.test_schedule import new_master

API = "/api/v1"


def cancel(client, sc, tokens, reason=None):
    return client.post(f"{API}/appointments/{sc['id']}/cancel", headers=auth_header(tokens), json={"reason": reason})


def status_of(admin, appointment_id):
    with admin.connect() as c:
        return c.execute(text("SELECT status::text FROM appointments WHERE id = :i"), {"i": appointment_id}).scalar()


def test_master_cancels_own_pending_booking(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    r = cancel(client, sc, sc["master"]["tokens"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "cancelled"
    assert status_of(admin, sc["id"]) == "cancelled"
    (got,) = notes(admin, sc["customer"]["user"]["id"], "booking_cancelled")
    assert got.title == "Bron bekor qilindi"
    # Ustaning o'ziga "bekor qilindi" xabari yozilmaydi (o'zi bosdi)
    assert notes(admin, sc["master"]["tokens"]["user"]["id"], "booking_cancelled") == []
    # Ikkinchi bosish — bron allaqachon yopiq
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 409


def test_master_cancels_own_confirmed_booking(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    confirm(client, sc)
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 200
    assert status_of(admin, sc["id"]) == "cancelled"


def test_other_master_cannot_cancel(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    other = new_master(client, sc["biz"], sc["service"])
    assert cancel(client, sc, other["tokens"]).status_code == 404
    assert status_of(admin, sc["id"]) == "pending"


def test_started_booking_cannot_be_cancelled(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET starts_at = now() - interval '5 minutes', ends_at = now() + interval '55 minutes' "
                       "WHERE id = :i"), {"i": sc["id"]})
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 409
    assert status_of(admin, sc["id"]) == "pending"


def test_dismissed_master_cannot_cancel(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    with admin.begin() as c:
        c.execute(text("UPDATE business_members SET is_active = false WHERE id = :m"), {"m": sc["master"]["member"]["id"]})
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 404
    assert status_of(admin, sc["id"]) == "pending"


def test_client_and_director_still_cancel(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    assert cancel(client, sc, sc["customer"]).status_code == 200
    sc2 = scenario(client, superadmin, admin=admin)
    r = cancel(client, sc2, sc2["biz"]["owner"])
    assert r.status_code == 200, r.text


def test_master_without_own_booking_right_cannot_cancel(client, superadmin, admin, outbox):
    """Direktor xodimdan "o'z bronlarini boshqarish" huquqini olib qo'ysa — bekor qila olmaydi"""
    sc = scenario(client, superadmin, admin=admin)
    r = client.put(f"{API}/businesses/{sc['biz']['id']}/members/{sc['master']['member']['id']}/permissions/appointments.manage_own",
                   headers=auth_header(sc["biz"]["owner"]), json={"granted": False})
    assert r.status_code == 204, r.text
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 404
    assert status_of(admin, sc["id"]) == "pending"


def test_master_reads_cancel_reasons_but_cannot_edit(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    url = f"{API}/businesses/{sc['biz']['id']}/cancel-reasons"
    r = client.get(url, headers=auth_header(sc["master"]["tokens"]))
    assert r.status_code == 200, r.text
    assert client.post(url, headers=auth_header(sc["master"]["tokens"]), json={"name": "Usta sababi", "sort_order": 1}).status_code == 403


def contact(client, sc, tokens):
    return client.get(f"{API}/appointments/{sc['id']}/client-contact", headers=auth_header(tokens))


def test_master_calls_client_of_own_pending_booking(client, superadmin, admin, outbox):
    """"Telefon qilish": tasdiq kutayotgan o'z broni — raqam beriladi va auditga yoziladi"""
    sc = scenario(client, superadmin, admin=admin)
    r = contact(client, sc, sc["master"]["tokens"])
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == sc["customer"]["user"]["phone"] and r.json()["tel_url"].startswith("tel:+998")
    with admin.connect() as c:
        assert c.execute(text("SELECT count(*) FROM audit_logs WHERE action = 'view_phone' AND entity_id = :i"),
                         {"i": sc["id"]}).scalar() == 1
    # Boshqa usta — yo'q
    other = new_master(client, sc["biz"], sc["service"])
    assert contact(client, sc, other["tokens"]).status_code == 404


def test_master_no_phone_after_confirm_without_alert(client, superadmin, admin, outbox):
    """Tasdiqlangandan keyin raqam avvalgidek faqat ochiq ogohlantirish bo'yicha (006)"""
    sc = scenario(client, superadmin, admin=admin)
    confirm(client, sc)
    assert contact(client, sc, sc["master"]["tokens"]).status_code == 403


def test_master_without_own_right_gets_no_phone(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    client.put(f"{API}/businesses/{sc['biz']['id']}/members/{sc['master']['member']['id']}/permissions/appointments.manage_own",
               headers=auth_header(sc["biz"]["owner"]), json={"granted": False})
    assert contact(client, sc, sc["master"]["tokens"]).status_code == 403
