"""Mijoz bronni boshlanishidan kamida 10 daqiqa oldin bekor qiladi (sql/095, TZ 2026-12-15).

- 10 daqiqadan ko'p qolsa — mijoz bekor qiladi, vaqt darhol bo'sh ko'rinadi va ro'yxat tartibli;
- 10 daqiqa va undan kam qolsa — 409 cancel_too_late, tushunarli xabar, bron o'zgarmaydi;
- muassasa (usta o'z broniga, direktor) — avvalgidek bron boshlangunicha.
"""
from sqlalchemy import text

from tests.conftest import auth_header
from tests.test_confirm_followup import admin, outbox, scenario  # noqa: F401  (fixture)
from tests.test_schedule import slots

API = "/api/v1"


def cancel(client, sc, tokens):
    return client.post(f"{API}/appointments/{sc['id']}/cancel", headers=auth_header(tokens), json={"reason": None})


def starts_in(admin, appointment_id, minutes: float):
    """Bronni hozirdan `minutes` daqiqa keyinga suradi (davomiyligi saqlanadi)"""
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET ends_at = now() + make_interval(secs => :m * 60) + (ends_at - starts_at), "
                       "starts_at = now() + make_interval(secs => :m * 60) WHERE id = :i"), {"m": minutes, "i": appointment_id})


def status_of(admin, appointment_id):
    with admin.connect() as c:
        return c.execute(text("SELECT status::text FROM appointments WHERE id = :i"), {"i": appointment_id}).scalar()


def test_client_cancels_more_than_10_minutes_before(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    starts_in(admin, sc["id"], 11)
    r = cancel(client, sc, sc["customer"])
    assert r.status_code == 200, r.text
    assert status_of(admin, sc["id"]) == "cancelled"


def test_client_blocked_10_minutes_or_less(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    for minutes in (9.5, 5, 1):
        starts_in(admin, sc["id"], minutes)
        r = cancel(client, sc, sc["customer"])
        assert r.status_code == 409, (minutes, r.text)
        assert r.json()["detail"]["code"] == "cancel_too_late"
        assert "10 daqiqadan kam" in r.json()["detail"]["message"]
    assert status_of(admin, sc["id"]) == "pending"


def test_staff_still_cancels_close_to_start(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    starts_in(admin, sc["id"], 5)
    assert cancel(client, sc, sc["master"]["tokens"]).status_code == 200
    sc2 = scenario(client, superadmin, admin=admin)
    starts_in(admin, sc2["id"], 3)
    assert cancel(client, sc2, sc2["biz"]["owner"]).status_code == 200
    # Boshlangan bron — hech kimga (avvalgidek)
    sc3 = scenario(client, superadmin, admin=admin)
    starts_in(admin, sc3["id"], -1)
    assert cancel(client, sc3, sc3["biz"]["owner"]).status_code == 409


def test_cancelled_time_returns_to_slots_in_order(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)            # ertaga 10:00, 60 daqiqa
    before = slots(client, sc["master"], sc["service"], sc["day"])
    assert "10:00" not in before and "10:30" not in before
    assert cancel(client, sc, sc["customer"]).status_code == 200
    after = slots(client, sc["master"], sc["service"], sc["day"])
    assert "10:00" in after and "10:30" in after
    assert after == sorted(after) and len(after) == len(set(after))
    assert set(before) < set(after)
