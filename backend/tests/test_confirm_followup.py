"""Bronni ikki bosqichli tasdiqlash va 30 daqiqalik kuzatuv (sql/072):
mijoz bron qiladi -> mutaxassisga "tasdiqlaysizmi?" -> mutaxassis tasdiqlaydi -> mijozga "Borasizmi?" ->
30 daqiqada javob bo'lmasa — mutaxassisga SMS + ilova/panel ogohlantirishi. Barcha yo'nalishlar uchun bir xil."""
import pytest
from sqlalchemy import create_engine, text

from app import worker
from app.core.config import get_settings
from app.services import push, sms
from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login
from tests.test_schedule import TZ, day_from_today, new_master, new_service


@pytest.fixture(scope="module")
def admin():
    engine = create_engine(get_settings().migration_database_url)
    yield engine
    engine.dispose()


@pytest.fixture()
def outbox(monkeypatch):
    """SMS va Expo o'rniga: yuborilganlar ro'yxatga yig'iladi."""
    sent = []
    monkeypatch.setattr(sms, "send_text", lambda phone, msg: sent.append((phone, msg)))
    monkeypatch.setattr(push, "send", lambda messages: [{"status": "ok"} for _ in messages])
    monkeypatch.setattr(get_settings(), "unconfirmed_sms_enabled", True)
    return sent


@pytest.fixture(scope="module")
def cats(client):
    return {c["slug"]: c["id"] for c in client.get("/api/v1/catalog/categories").json()}


def scenario(client, superadmin, category_id=None):
    """Muassasa, mutaxassis, mijoz; mijoz ertaga 10:00 ga ilovadan bron qiladi ('pending')."""
    biz = create_business(client, superadmin, **({"category_id": category_id} if category_id else {}))
    s = new_service(client, biz, duration=60)
    master = new_master(client, biz, s)
    customer = otp_login(client, new_phone(), "Mijoz Tasdiqsiz")
    day = day_from_today(biz, 1)
    r = client.post("/api/v1/appointments", headers=auth_header(customer), json={
        "member_id": master["member"]["id"], "service_id": s["id"], "starts_at": f"{day}T10:00:00{TZ}"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "pending"
    return {"biz": biz, "master": master, "customer": customer, "id": r.json()["id"], "service": s, "day": day}


def notes(admin, user_id, type_):
    with admin.connect() as c:
        return c.execute(text("SELECT title, body, data FROM notifications WHERE user_id = :u AND type = :t ORDER BY id"),
                         {"u": user_id, "t": type_}).all()


def confirm(client, sc, tokens=None):
    r = client.patch(f"/api/v1/businesses/{sc['biz']['id']}/appointments/{sc['id']}/status",
                     headers=auth_header(tokens or sc["master"]["tokens"]), json={"status": "confirmed"})
    assert r.status_code == 200, r.text


def elapse(admin, appointment_id, minutes=31):
    with admin.begin() as c:
        c.execute(text("UPDATE appointment_confirm_followups SET notified_at = now() - make_interval(mins => :m) "
                       "WHERE appointment_id = :a"), {"a": appointment_id, "m": minutes})


def followup(admin, appointment_id):
    with admin.connect() as c:
        return c.execute(text("SELECT alerted_at IS NOT NULL AS closed, outcome FROM appointment_confirm_followups "
                              "WHERE appointment_id = :a"), {"a": appointment_id}).mappings().first()


def master_phone(admin, sc):
    with admin.connect() as c:
        return c.scalar(text("SELECT phone FROM users WHERE id = :u"), {"u": sc["master"]["tokens"]["user"]["id"]})


@pytest.mark.parametrize("slug", ["barbershop", "dental", "ent", "face_care", "spa", "beauty_salon"])
def test_full_flow_for_every_direction(client, superadmin, admin, outbox, cats, slug):
    sc = scenario(client, superadmin, cats[slug])
    master_uid, customer_uid = sc["master"]["tokens"]["user"]["id"], sc["customer"]["user"]["id"]

    # 1) Mutaxassisga "tasdiqlaysizmi?"
    new = notes(admin, master_uid, "booking_new")
    assert len(new) == 1 and new[0].title == "Yangi bron — tasdiqlaysizmi?" and new[0].data["action"] == "confirm_booking"

    # 2-3) Tasdiqlash -> mijozga "Borasizmi?"; kuzatuv boshlandi
    confirm(client, sc)
    got = notes(admin, customer_uid, "booking_confirmed")
    assert len(got) == 1 and "Borasizmi" in got[0].body and got[0].data["action"] == "confirm_attendance"
    assert followup(admin, sc["id"]) == {"closed": False, "outcome": None}

    # 30 daqiqa o'tmagan — hech narsa
    elapse(admin, sc["id"], minutes=29)
    assert worker.unconfirmed_followups() == 0 and outbox == []

    # 4) 30 daqiqa o'tdi -> mutaxassisga bitta SMS (mijoz ismi, telefoni, vaqt) va ilovada ogohlantirish
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 1
    assert len(outbox) == 1
    phone, body = outbox[0]
    assert phone == master_phone(admin, sc)
    assert "Mijoz Tasdiqsiz" in body and "10:00" in body and "+998" in body
    assert followup(admin, sc["id"]) == {"closed": True, "outcome": "sms_sent"}
    alert = notes(admin, master_uid, "attendance_alert")
    assert len(alert) == 1 and alert[0].title == "Mijoz tasdiqlamadi" and alert[0].data["reason"] == "not_confirmed"

    # Qayta ishga tushsa ham SMS ikkinchi marta ketmaydi
    assert worker.unconfirmed_followups() == 0 and worker.run_once()["unconfirmed"] == 0 and len(outbox) == 1

    # Mutaxassis jadvalida "bog'laning" belgisi va qo'ng'iroq tugmasi ishlaydi (auditga yoziladi)
    h = auth_header(sc["master"]["tokens"])
    day_list = client.get(f"/api/v1/businesses/{sc['biz']['id']}/appointments", headers=h,
                          params={"date": sc["day"]}).json()
    row = next(a for a in day_list if a["id"] == sc["id"])
    assert row["needs_contact"] is True and row["attendance"] == "no_response"
    r = client.get(f"/api/v1/appointments/{sc['id']}/client-contact", headers=h)
    assert r.status_code == 200, r.text

    # Mijoz keyin "Boraman" desa — mutaxassisga "qo'ng'iroq kerak emas", belgi yo'qoladi
    assert client.post(f"/api/v1/appointments/{sc['id']}/attend", headers=auth_header(sc["customer"])).status_code == 204
    assert len(notes(admin, master_uid, "attendance_confirmed")) == 1
    row = next(a for a in client.get(f"/api/v1/businesses/{sc['biz']['id']}/appointments", headers=h,
                                     params={"date": sc["day"]}).json() if a["id"] == sc["id"])
    assert row["needs_contact"] is False and row["attendance"] == "confirmed"


def test_client_confirms_in_time_no_sms(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin)
    confirm(client, sc)
    assert client.post(f"/api/v1/appointments/{sc['id']}/attend", headers=auth_header(sc["customer"])).status_code == 204
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 0 and outbox == []
    assert followup(admin, sc["id"]) == {"closed": True, "outcome": "skipped"}
    assert notes(admin, sc["master"]["tokens"]["user"]["id"], "attendance_alert") == []


def test_cancelled_or_moved_booking_no_sms(client, superadmin, admin, outbox):
    cancelled = scenario(client, superadmin)
    confirm(client, cancelled)
    r = client.post(f"/api/v1/appointments/{cancelled['id']}/cancel", headers=auth_header(cancelled["customer"]),
                    json={"reason": "Rejalar o'zgardi"})
    assert r.status_code == 200, r.text

    moved = scenario(client, superadmin)
    confirm(client, moved)
    r = client.post(f"/api/v1/appointments/{moved['id']}/reschedule", headers=auth_header(moved["customer"]),
                    json={"starts_at": f"{moved['day']}T14:00:00{TZ}"})
    assert r.status_code == 200, r.text

    for sc in (cancelled, moved):
        elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 0 and outbox == []
    assert followup(admin, cancelled["id"])["outcome"] == "skipped"
    assert followup(admin, moved["id"])["outcome"] == "skipped"


def test_receptionist_confirm_also_starts_followup_and_managers_get_alert(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin)
    rec = add_member(client, sc["biz"], "receptionist")
    confirm(client, sc, rec["tokens"])
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 1 and len(outbox) == 1
    # SMS faqat mutaxassisga; ilova/panel ogohlantirishi mutaxassis, qabulxona va direktorga
    assert outbox[0][0] == master_phone(admin, sc)
    for tokens in (sc["master"]["tokens"], rec["tokens"], sc["biz"]["owner"]):
        assert len(notes(admin, tokens["user"]["id"], "attendance_alert")) == 1


def test_sms_disabled_still_alerts_in_app(client, superadmin, admin, outbox, monkeypatch):
    monkeypatch.setattr(get_settings(), "unconfirmed_sms_enabled", False)
    sc = scenario(client, superadmin)
    confirm(client, sc)
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 1 and outbox == []
    assert followup(admin, sc["id"]) == {"closed": True, "outcome": "sms_disabled"}
    assert len(notes(admin, sc["master"]["tokens"]["user"]["id"], "attendance_alert")) == 1


def test_sms_failure_is_not_retried(client, superadmin, admin, outbox, monkeypatch):
    calls = []

    def broken(phone, msg):
        calls.append(phone)
        raise sms.SmsError("Eskiz rad etdi")
    monkeypatch.setattr(sms, "send_text", broken)
    sc = scenario(client, superadmin)
    confirm(client, sc)
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 1
    assert worker.unconfirmed_followups() == 0 and len(calls) == 1
    assert followup(admin, sc["id"])["outcome"] == "sms_failed"


def test_reception_booking_without_pending_has_no_followup(client, superadmin, admin, outbox):
    """Qabulxona yozgan bron darhol 'confirmed' — mijozga qo'shimcha xabar va SMS kuzatuvi yo'q."""
    sc = scenario(client, superadmin)
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET status = 'confirmed' WHERE id = :a"), {"a": sc["id"]})
    assert followup(admin, sc["id"]) is not None              # pending -> confirmed: kuzatuv bor
    with admin.begin() as c:
        aid = c.scalar(text("""
            INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status)
            SELECT business_id, client_id, member_id, starts_at + interval '3 hours', ends_at + interval '3 hours',
                   'confirmed' FROM appointments WHERE id = :a RETURNING id"""), {"a": sc["id"]})
    assert followup(admin, aid) is None


def test_push_has_attend_buttons():
    row = {"type": "booking_confirmed", "id": 1, "title": "Bron tasdiqlandi", "body": "x", "data": {"appointment_id": 5}}
    [m] = push.build_messages({"token": "t", "platform": "android"}, row)
    assert m["categoryId"] == "booking_alarm" and m["data"]["appointment_id"] == 5
    other = push.build_messages({"token": "t", "platform": "android"}, {**row, "type": "booking_new"})
    assert "categoryId" not in other[0]


def test_followups_table_closed_for_direct_writes(client, superadmin, admin, outbox):
    """RLS: mijoz va xodim kuzatuv jadvaliga to'g'ridan-to'g'ri yoza olmaydi, begona bronni ko'rmaydi."""
    from app.db.session import api_session
    sc = scenario(client, superadmin)
    confirm(client, sc)
    other = otp_login(client, new_phone(), "Begona")
    with api_session(other["user"]["id"]) as db:
        assert db.scalar(text("SELECT count(*) FROM appointment_confirm_followups WHERE appointment_id = :a"),
                         {"a": sc["id"]}) == 0
    for uid in (sc["customer"]["user"]["id"], sc["master"]["tokens"]["user"]["id"]):
        with api_session(uid) as db:
            with pytest.raises(Exception):
                db.execute(text("UPDATE appointment_confirm_followups SET alerted_at = now(), outcome = 'skipped' "
                                "WHERE appointment_id = :a"), {"a": sc["id"]})
                db.commit()
    assert followup(admin, sc["id"]) == {"closed": False, "outcome": None}
