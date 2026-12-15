"""Bo'sh vaqtga tezkor bron: xodim o'ziga, qabulxona istalgan mutaxassisga (sql/085_quick_booking.sql)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.db.session import api_session, worker_session
from tests.conftest import add_member, auth_header, create_business, new_phone, without_business_hours
from tests.test_appointments import at
from tests.test_reception_mode import pay, url
from tests.test_schedule import day_from_today, new_master, new_service

TZ = timezone(timedelta(hours=5))
ALWAYS = [{"weekday": d, "start_time": "00:00", "end_time": "23:59"} for d in range(1, 8)]


@pytest.fixture()
def biz(client, superadmin):
    return without_business_hours(create_business(client, superadmin, modules=("booking", "finance", "payroll")))


@pytest.fixture()
def ctx(client, biz):
    """Qabulxonasi bor muassasa, ikki usta (kecha-yu kunduz ishlaydi), 10 daqiqalik xizmat."""
    service = new_service(client, biz, duration=10)
    return {"service": service, "a": new_master(client, biz, service, schedule=ALWAYS),
            "b": new_master(client, biz, service, schedule=ALWAYS), "rec": add_member(client, biz, "receptionist"),
            "day": day_from_today(biz, 1)}


def mid(m):
    return m["member"]["id"]


def now_book(client, biz, ctx, tokens, member=None, **extra):
    body = {"service_id": ctx["service"]["id"], "client_name": "Yo'lovchi", **extra}
    if member:
        body["member_id"] = mid(member)
    return client.post(url(biz, "reception/walk-in"), headers=auth_header(tokens), json=body)


def later(client, biz, ctx, tokens, member, clock, **extra):
    return client.post(url(biz, "reception/appointments"), headers=auth_header(tokens), json={
        "member_id": mid(member), "service_id": ctx["service"]["id"], "starts_at": at(ctx["day"], clock),
        "client_name": "Yozilgan Mijoz", **extra})


def plan(biz, member, kind, start=None, end=None):
    """Bugungi kunlik smena (staff_days) — direktor nomidan, RLS orqali."""
    with api_session(biz["owner"]["user"]["id"]) as db:
        db.execute(text("INSERT INTO staff_days (business_id, member_id, day, kind, start_time, end_time) "
                        "VALUES (:b, :m, :d, :k, :s, :e)"),
                   {"b": biz["id"], "m": mid(member), "d": datetime.now(TZ).date(), "k": kind, "s": start, "e": end})
        db.commit()


def test_staff_books_now_for_self_and_money_waits_for_reception(client, biz, ctx):
    a, b, rec = ctx["a"], ctx["b"], ctx["rec"]
    r = now_book(client, biz, ctx, a["tokens"], a)
    assert r.status_code == 201, r.text
    visit = r.json()
    assert (visit["member_id"], visit["status"], visit["client_name"]) == (mid(a), "in_progress", "Yo'lovchi")
    assert now_book(client, biz, ctx, a["tokens"], b).status_code == 403           # hamkasbiga
    assert now_book(client, biz, ctx, a["tokens"]).status_code == 403              # "istalgan"
    assert now_book(client, biz, ctx, a["tokens"], a).status_code == 409           # o'zi band

    # Pul qoidasi o'zgarmagan: to'lovni qabulxona tasdiqlaguncha hisobotga tushmaydi
    assert pay(client, biz, a["tokens"], visit["id"]).status_code == 403
    r = client.patch(url(biz, f"appointments/{visit['id']}/status"), headers=auth_header(a["tokens"]),
                     json={"status": "completed"})
    assert r.status_code == 200, r.text
    assert client.post(url(biz, f"appointments/{visit['id']}/payment-received"), headers=auth_header(a["tokens"]),
                       json={"method": "cash"}).status_code == 403
    d = datetime.now(TZ).date().isoformat()
    report = lambda: client.get(url(biz, f"reports?date_from={d}&date_to={d}"), headers=auth_header(biz["owner"])).json()
    assert report()["bookings"]["awaiting_payment"] == 1
    assert client.post(url(biz, f"appointments/{visit['id']}/payment-received"), headers=auth_header(rec["tokens"]),
                       json={"method": "cash"}).status_code == 200
    assert report()["bookings"]["awaiting_payment"] == 0


def test_director_can_still_close_booking_for_one_person(client, biz, ctx):
    a = ctx["a"]
    r = client.put(url(biz, f"members/{mid(a)}/permissions/appointments.manage_own"), headers=auth_header(biz["owner"]),
                   json={"granted": False})
    assert r.status_code == 204, r.text
    assert now_book(client, biz, ctx, a["tokens"], a).status_code == 403
    assert later(client, biz, ctx, a["tokens"], a, "10:00").status_code == 403


def test_client_without_phone(client, biz, ctx):
    rec = auth_header(ctx["rec"]["tokens"])
    one = later(client, biz, ctx, ctx["a"]["tokens"], ctx["a"], "10:00")
    two = later(client, biz, ctx, ctx["rec"]["tokens"], ctx["b"], "10:00", client_phone="")
    assert (one.status_code, two.status_code) == (201, 201), (one.text, two.text)
    found = [c for c in client.get(url(biz, "clients?q=Yozilgan"), headers=rec).json()]
    assert [c["phone"] for c in found] == [None, None]                             # har biri alohida odam
    # Telefonini keyin yozib qo'yish mumkin; noto'g'ri raqam avvalgidek rad etiladi
    phone = new_phone()
    r = client.patch(url(biz, f"clients/{found[0]['id']}"), headers=rec, json={"phone": phone})
    assert r.status_code == 200 and r.json()["phone"] == phone
    assert later(client, biz, ctx, ctx["rec"]["tokens"], ctx["b"], "11:00", client_phone="123").status_code == 422
    # Eslatma navbatiga tushmaydi (yuboradigan joy yo'q)
    with worker_session() as db:
        ids = {r.appointment_id for r in db.execute(text("SELECT * FROM app.next_due_reminder(100000)"))}
        assert two.json()["id"] not in ids
        db.rollback()


def test_day_off_and_special_shift(client, biz, ctx):
    a, b, rec = ctx["a"], ctx["b"], ctx["rec"]
    plan(biz, a, "day_off")
    now = datetime.now(TZ)
    # b: smenasi allaqachon tugagan (yoki hali boshlanmagan) — hozir ish vaqti emas
    plan(biz, b, "work", *(("00:00", "00:30") if now.hour >= 1 else ("12:00", "13:00")))
    r = client.get(url(biz, f"reception/walk-in?service_id={ctx['service']['id']}"), headers=auth_header(rec["tokens"]))
    assert [(o["free"], o["on_shift"]) for o in r.json()] == [(True, False)] * 2

    for who, member in ((a, a), (rec, a), (rec, b)):
        r = now_book(client, biz, ctx, who["tokens"], member)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "outside_hours", r.text
    assert now_book(client, biz, ctx, rec["tokens"]).json()["detail"]["code"] == "nobody_free"
    # Xodim cheklovni o'zi chetlab o'tolmaydi, qabulxona esa ataylab tasdiqlay oladi
    assert now_book(client, biz, ctx, a["tokens"], a, outside_hours=True).status_code == 409
    assert now_book(client, biz, ctx, rec["tokens"], outside_hours=True).status_code == 409
    assert now_book(client, biz, ctx, rec["tokens"], a, outside_hours=True).status_code == 201


def test_busy_and_outside_hours_rejected(client, biz, ctx):
    a = ctx["a"]
    assert later(client, biz, ctx, a["tokens"], a, "10:00").status_code == 201
    assert later(client, biz, ctx, ctx["rec"]["tokens"], a, "10:05").status_code == 409
    evening = new_master(client, biz, ctx["service"], schedule=[{**d, "start_time": "14:00", "end_time": "18:00"} for d in ALWAYS])
    assert later(client, biz, ctx, evening["tokens"], evening, "13:55").status_code == 409
    assert later(client, biz, ctx, evening["tokens"], evening, "17:55").status_code == 409    # 18:00 dan oshib ketadi
    assert later(client, biz, ctx, evening["tokens"], evening, "17:50").status_code == 201


def test_master_and_reception_at_the_same_moment(client, biz, ctx):
    a, rec = ctx["a"], ctx["rec"]
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(pool.map(lambda t: now_book(client, biz, ctx, t, a).status_code,
                                [a["tokens"], rec["tokens"], a["tokens"], rec["tokens"]]))
    assert codes == [201, 409, 409, 409]


def test_other_business_is_closed(client, superadmin, biz, ctx):
    stranger = create_business(client, superadmin)
    master = new_master(client, stranger, new_service(client, stranger))
    for tokens in (stranger["owner"], master["tokens"]):
        assert now_book(client, biz, ctx, tokens, ctx["a"]).status_code == 403
        assert later(client, biz, ctx, tokens, ctx["a"], "10:00").status_code == 403


# ─── "Hozir" bo'shligi server bron qoidasi bilan bir xil (sql/086) ─────────────────────────────
def options(client, biz, ctx, tokens):
    r = client.get(url(biz, f"reception/walk-in?service_id={ctx['service']['id']}"), headers=auth_header(tokens))
    assert r.status_code == 200, r.text
    return {o["member_id"]: o for o in r.json()}


def sql(biz, query, **params):
    with api_session(biz["owner"]["user"]["id"]) as db:
        db.execute(text(query), params)
        db.commit()


def put_booking(biz, ctx, member, start_min, minutes, buffer=0):
    """Tayyor bron: hozirdan start_min daqiqa keyin (manfiy — boshlanib ketgan)."""
    from sqlalchemy import create_engine
    from app.core.config import get_settings
    eng = create_engine(get_settings().migration_database_url)
    with eng.begin() as db:
        client_id = db.scalar(text("INSERT INTO business_clients (business_id, full_name) VALUES (:b, 'Oldingi') RETURNING id"),
                              {"b": biz["id"]})
        db.execute(text("""
            INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status, source, total_price, buffer_min)
            VALUES (:b, :c, :m, date_trunc('minute', now()) + make_interval(mins => :s),
                    date_trunc('minute', now()) + make_interval(mins => :s + :l), 'confirmed', 'admin', 0, :buf)
        """), {"b": biz["id"], "c": client_id, "m": mid(member), "s": start_min, "l": minutes, "buf": buffer})
    eng.dispose()


def test_cleanup_buffer_counts_as_busy(client, biz, ctx):
    a, b, rec = ctx["a"], ctx["b"], ctx["rec"]
    put_booking(biz, ctx, a, -30, 25, buffer=15)                    # mijoz ketgan, usta yana ~10 daqiqa band
    seen = options(client, biz, ctx, rec["tokens"])
    assert (seen[mid(a)]["free"], seen[mid(b)]["free"]) == (False, True)
    assert now_book(client, biz, ctx, rec["tokens"], a).status_code == 409
    r = now_book(client, biz, ctx, rec["tokens"])                   # "istalgan" — bo'shiga o'tadi
    assert r.status_code == 201 and r.json()["member_id"] == mid(b)


def test_own_buffer_before_next_booking(client, biz, ctx):
    """Xizmatning o'z buferi keyingi bronga tegsa: avval ekranda "Bo'sh", bosilganda 409 edi."""
    a, b, rec = ctx["a"], ctx["b"], ctx["rec"]
    sql(biz, "UPDATE services SET buffer_min = 20 WHERE id = :s", s=ctx["service"]["id"])
    put_booking(biz, ctx, a, 15, 30)
    o = options(client, biz, ctx, rec["tokens"])[mid(a)]
    assert o["free"] is False and o["room_free"] is True
    assert datetime.fromisoformat(o["busy_from"]) > datetime.now(timezone.utc)      # hozir emas, birozdan keyin band
    assert now_book(client, biz, ctx, a["tokens"], a).status_code == 409
    r = now_book(client, biz, ctx, rec["tokens"])
    assert r.status_code == 201 and r.json()["member_id"] == mid(b)


def test_busy_room_is_reported(client, biz, ctx):
    a, b, rec = ctx["a"], ctx["b"], ctx["rec"]
    sql(biz, "INSERT INTO resources (business_id, name, kind, capacity) VALUES (:b, 'Yagona kreslo', 'chair', 1)", b=biz["id"])
    sql(biz, "INSERT INTO service_resources (business_id, service_id, resource_id) "
             "SELECT :b, :s, id FROM resources WHERE business_id = :b", b=biz["id"], s=ctx["service"]["id"])
    assert now_book(client, biz, ctx, rec["tokens"], a).status_code == 201
    o = options(client, biz, ctx, rec["tokens"])[mid(b)]
    assert (o["free"], o["room_free"], o["busy_until"]) == (False, False, None)
    for member in (b, None):
        r = now_book(client, biz, ctx, rec["tokens"], member)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "resource_busy", r.text


def test_no_phone_means_no_sms_anywhere(client, biz, ctx, monkeypatch):
    from app import worker
    from app.services import sms
    sent = []
    for name in ("send_text", "send_otp"):
        monkeypatch.setattr(sms, name, lambda *a, **k: sent.append(a))
    assert now_book(client, biz, ctx, ctx["a"]["tokens"], ctx["a"]).status_code == 201
    assert later(client, biz, ctx, ctx["a"]["tokens"], ctx["a"], "12:00").status_code == 201
    worker.run_once()
    assert sent == []
