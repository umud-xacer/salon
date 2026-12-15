"""Ish vaqti yagona qoida (sql/096, TZ 2026-12-15 — bagaty: ilovada "00:00–20:00", panelda "00:00–12:00").

Bron qilinadigan vaqt = usta jadvali ∩ muassasa ish vaqti; mijozga ko'rinadigan ish vaqti va "Hozir ochiq" — shundan.
"""
import datetime as dt

import pytest
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from tests.conftest import auth_header, create_business
from tests.test_schedule import day_from_today, new_master, new_service, slots, url

ADMIN = create_engine(get_settings().migration_database_url, pool_pre_ping=True)


def next_weekday(biz, iso: int) -> dt.date:
    """Kelasi (ertadan boshlab) shu hafta kuni — muassasa mahalliy sanasi bo'yicha"""
    base = day_from_today(biz, 1)
    return base + dt.timedelta(days=(iso - base.isoweekday()) % 7)


def week(start: str, end: str, days=range(1, 8)):
    return [{"weekday": d, "start_time": start, "end_time": end, "breaks": []} for d in days]


def detail_hours(client, biz):
    r = client.get(f"/api/v1/catalog/businesses/{biz['slug']}")
    assert r.status_code == 200, r.text
    return {h["weekday"]: (h["opens_at"][:5], h["closes_at"][:5]) for h in r.json()["hours"]}


def set_hours(client, biz, days):
    r = client.put(url(biz, "hours"), headers=auth_header(biz["owner"]), json={"days": days})
    assert r.status_code == 200, r.text


@pytest.fixture()
def biz(client, superadmin):
    b = create_business(client, superadmin, open_sunday=False)
    # Muassasa: dushanba–shanba 09:00–20:00, yakshanba yopiq (yangi muassasaning odatiy holati)
    set_hours(client, b, [{"weekday": d, "opens_at": "09:00", "closes_at": "20:00"} for d in range(1, 7)])
    return b


def test_app_hours_follow_staff_schedule(client, biz):
    """bagaty holati: jadval torroq — ilova ham shuni ko'rsatadi, bron ham shu oraliqda"""
    s = new_service(client, biz)
    sched = week("10:00", "16:00")
    sched[1] = {"weekday": 2, "start_time": "00:00", "end_time": "12:00", "breaks": []}   # seshanba 00–12
    m = new_master(client, biz, s, schedule=sched)
    set_hours(client, biz, [{"weekday": d, "opens_at": "00:00" if d == 2 else "09:00", "closes_at": "20:00"}
                            for d in range(1, 7)])
    hours = detail_hours(client, biz)
    assert hours[1] == ("10:00", "16:00")
    assert hours[2] == ("00:00", "12:00")               # avval ilova "00:00–20:00" derdi
    assert 7 not in hours                               # yakshanba muassasa yopiq — jadvalda bo'lsa ham

    tue = slots(client, m, s, next_weekday(biz, 2))
    assert tue and tue[0] == "00:00" and max(tue) < "12:00"
    mon = slots(client, m, s, next_weekday(biz, 1))
    assert mon[0] == "10:00" and max(mon) <= "15:00"


def test_closed_day_has_no_slots_even_if_schedule_has_it(client, biz):
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=week("09:00", "18:00"))
    assert slots(client, m, s, next_weekday(biz, 7)) == []          # yakshanba — muassasa yopiq
    assert slots(client, m, s, next_weekday(biz, 3))                 # chorshanba — bor


def test_schedule_wider_than_hours_is_clipped(client, biz):
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=week("07:00", "23:00"))
    wed = slots(client, m, s, next_weekday(biz, 3))
    assert wed[0] == "09:00" and max(wed) <= "19:30"
    assert detail_hours(client, biz)[3] == ("09:00", "20:00")


def test_business_without_hours_uses_schedule(client, biz):
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=week("08:00", "12:00"))
    with ADMIN.begin() as c:
        c.execute(text("DELETE FROM business_hours WHERE business_id = :b"), {"b": biz["id"]})
    sun = slots(client, m, s, next_weekday(biz, 7))
    assert sun[0] == "08:00" and max(sun) < "12:00"
    assert detail_hours(client, biz)[7] == ("08:00", "12:00")


def test_staff_without_schedule_uses_business_hours(client, biz):
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=None)
    thu = slots(client, m, s, next_weekday(biz, 4))
    assert thu[0] == "09:00"
    assert slots(client, m, s, next_weekday(biz, 7)) == []


def test_several_staff_span_and_business_without_staff(client, biz):
    s = new_service(client, biz)
    new_master(client, biz, s, schedule=week("09:00", "13:00"))
    new_master(client, biz, s, schedule=week("15:00", "19:00", days=[1, 2, 3]))
    hours = detail_hours(client, biz)
    assert hours[1] == ("09:00", "19:00") and hours[4] == ("09:00", "13:00") and 7 not in hours


def test_no_bookable_staff_shows_business_hours(client, biz):
    """Bron qilinadigan usta yo'q (masalan, dorixona) — muassasa ish vaqtining o'zi"""
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=week("10:00", "11:00"))
    with ADMIN.begin() as c:
        c.execute(text("UPDATE business_members SET is_bookable = false WHERE business_id = :b"), {"b": biz["id"]})
    assert detail_hours(client, biz) == {d: ("09:00", "20:00") for d in range(1, 7)}
    assert m


def test_open_now_matches_staff_window(client, biz):
    s = new_service(client, biz)
    new_master(client, biz, s, schedule=week("00:00", "00:01"))      # hech qachon "hozir" emas (deyarli)
    set_hours(client, biz, [{"weekday": d, "opens_at": "00:00", "closes_at": "23:59"} for d in range(1, 8)])
    with ADMIN.connect() as c:
        now_local = c.execute(text("SELECT (now() AT TIME ZONE 'Asia/Tashkent')::time")).scalar()
        is_open = c.execute(text("SELECT app.business_open_now(:b)"), {"b": biz["id"]}).scalar()
    assert is_open == (now_local < dt.time(0, 1))
    r = client.get(f"/api/v1/catalog/businesses/{biz['slug']}")
    assert r.json()["is_open_now"] == is_open


def test_explicit_day_plan_overrides_closed_day(client, biz):
    """Tabelda direktor qo'lda bergan smena — istisno: muassasa yopiq kuni ham shu oraliq"""
    s = new_service(client, biz)
    m = new_master(client, biz, s, schedule=week("09:00", "18:00"))
    sun = next_weekday(biz, 7)
    r = client.put(url(biz, f"timesheet/{m['member']['id']}/{sun}"), headers=auth_header(biz["owner"]),
                   json={"kind": "work", "start_time": "10:00", "end_time": "14:00"})
    assert r.status_code == 200, r.text
    got = slots(client, m, s, sun)
    assert got and got[0] == "10:00" and max(got) < "14:00"


def test_hours_functions_are_not_leaking(client, biz):
    """Ochiq bo'lmagan muassasa ish vaqti katalog funksiyasidan chiqmaydi; ichki funksiyalar app_api ga yopiq"""
    with ADMIN.begin() as c:
        c.execute(text("UPDATE businesses SET is_listed = false WHERE id = :b"), {"b": biz["id"]})
    from app.db.session import api_session
    with api_session(None) as db:
        assert db.execute(text("SELECT count(*) FROM app.business_week_hours(:b)"), {"b": biz["id"]}).scalar() == 0
    with ADMIN.connect() as c:
        for fn in ("app.member_windows(bigint,date)", "app.member_weekday_windows(bigint,integer)"):
            assert c.execute(text("SELECT has_function_privilege('app_api', CAST(:f AS regprocedure), 'EXECUTE')"),
                             {"f": fn}).scalar() is False
