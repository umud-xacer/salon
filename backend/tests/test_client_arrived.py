"""Mijoz ilovada "Keldim" bosadi -> mutaxassis, qabulxona va direktorga "Mijoz keldi" (sql/074).
Barcha yo'nalishlar uchun bir xil; takror bosish xabarni qaytarmaydi; begona yoki bekor bron — rad."""
import pytest
from sqlalchemy import text

from app import worker
from app.services import telegram_bot
from tests.conftest import add_member, auth_header, new_phone, otp_login
from tests.test_confirm_followup import admin, cats, confirm, elapse, followup, notes, outbox, scenario  # noqa: F401
from tests.test_staff_booking_alerts import book, due_now, flush, salon


def arrive(client, sc, tokens=None):
    return client.post(f"/api/v1/appointments/{sc['id']}/arrived", headers=auth_header(tokens or sc["customer"]))


def shift(admin, appointment_id, minutes_from_now: int):
    """Bronni hozirgi vaqtga yaqinlashtirish (test uchun)."""
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET starts_at = now() + make_interval(mins => :m), "
                       "ends_at = now() + make_interval(mins => :m + 60) WHERE id = :a"),
                  {"a": appointment_id, "m": minutes_from_now})


def uid(tokens) -> int:
    return tokens["user"]["id"]


@pytest.mark.parametrize("slug", ["barbershop", "dental", "ent", "face_care", "spa", "beauty_salon"])
def test_arrival_notifies_master_and_managers_once(client, superadmin, admin, outbox, cats, slug):
    sc = scenario(client, superadmin, cats[slug], admin=admin)
    rec = add_member(client, sc["biz"], "receptionist")
    confirm(client, sc)
    shift(admin, sc["id"], 10)

    r = arrive(client, sc)
    assert r.status_code == 200, r.text
    assert r.json() == {"notified": True}

    master, owner, reception = uid(sc["master"]["tokens"]), uid(sc["biz"]["owner"]), uid(rec["tokens"])
    for user in (master, owner, reception):
        got = notes(admin, user, "client_arrived")
        assert len(got) == 1, user
        title, body, data = got[0]
        assert title == "Mijoz keldi" and "Mijoz Tasdiqsiz keldi" in body
        assert data["appointment_id"] == sc["id"] and data["action"] == "client_arrived"
    # Mutaxassisning o'zi xizmat nomini ko'radi; boshqalar — qaysi mutaxassisga kelganini ham
    assert sc["service"]["name"] in notes(admin, master, "client_arrived")[0][1]
    assert "Xodim staff" in notes(admin, owner, "client_arrived")[0][1]
    # Mijozning o'ziga va begona muassasaga xabar yo'q
    assert notes(admin, uid(sc["customer"]), "client_arrived") == []

    # Belgi qo'yildi (qabulxona/usta "Mijoz keldi" bilan umumiy), bron faol qoldi
    row = client.get(f"/api/v1/businesses/{sc['biz']['id']}/appointments", headers=auth_header(sc["biz"]["owner"]),
                     params={"date": str(_local_day(admin, sc["id"]))}).json()
    mine = next(x for x in row if x["id"] == sc["id"])
    assert mine["arrived_at"] is not None and mine["status"] == "confirmed"

    # Takror bosish — xato emas, lekin xabar qayta ketmaydi
    again = arrive(client, sc)
    assert again.status_code == 200 and again.json() == {"notified": False}
    for user in (master, owner, reception):
        assert len(notes(admin, user, "client_arrived")) == 1


def _local_day(admin, appointment_id):
    with admin.connect() as c:
        return c.scalar(text("SELECT (a.starts_at AT TIME ZONE b.timezone)::date FROM appointments a "
                             "JOIN businesses b ON b.id = a.business_id WHERE a.id = :a"), {"a": appointment_id})


def test_arrival_closes_followup_and_no_telegram(client, superadmin, admin, outbox):
    """Mijoz kelgan — 30 daqiqalik "tasdiqlamadi" eslatmasi va Telegram ketmasligi kerak."""
    sc = scenario(client, superadmin, admin=admin)
    confirm(client, sc)
    shift(admin, sc["id"], 40)
    assert arrive(client, sc).status_code == 200
    elapse(admin, sc["id"])
    assert worker.unconfirmed_followups() == 0 and outbox == []
    assert followup(admin, sc["id"])["outcome"] == "skipped"
    assert notes(admin, uid(sc["master"]["tokens"]), "attendance_alert") == []


def test_pending_booking_arrival_does_not_ask_client_again(client, superadmin, admin, outbox):
    """Mutaxassis hali tasdiqlamagan bo'lsa ham mijoz keldi: bron 'confirmed' bo'ladi (avtomatik bekor bo'lmasin),
    mijozga "Borasizmi?" yuborilmaydi, kuzatuv ochilmaydi."""
    sc = scenario(client, superadmin, admin=admin)
    shift(admin, sc["id"], 5)
    assert arrive(client, sc).json() == {"notified": True}
    assert notes(admin, uid(sc["customer"]), "booking_confirmed") == []
    assert followup(admin, sc["id"]) is None
    assert len(notes(admin, uid(sc["master"]["tokens"]), "client_arrived")) == 1


def test_arrival_rejected_for_others_cancelled_and_wrong_time(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    confirm(client, sc)

    # Juda erta (ertangi bron) va juda kech
    r = arrive(client, sc)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_early"
    shift(admin, sc["id"], -61)                       # boshlanib, tugab bo'lgan
    r = arrive(client, sc)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_late"
    shift(admin, sc["id"], 10)

    # Boshqa mijoz, mutaxassis va kirmagan foydalanuvchi — bron "topilmaydi"
    stranger = otp_login(client, new_phone(), "Begona")
    assert arrive(client, sc, stranger).status_code == 404
    assert arrive(client, sc, sc["master"]["tokens"]).status_code == 404
    assert client.post(f"/api/v1/appointments/{sc['id']}/arrived").status_code == 401

    # Bekor qilingan bron (mijoz 10 daqiqa qolguncha bekor qiladi — sql/095)
    shift(admin, sc["id"], 30)
    assert client.post(f"/api/v1/appointments/{sc['id']}/cancel", headers=auth_header(sc["customer"]), json={}).status_code == 200
    r = arrive(client, sc)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_changeable"
    assert notes(admin, uid(sc["master"]["tokens"]), "client_arrived") == []


def test_name_falls_back_to_app_profile(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    with admin.begin() as c:
        c.execute(text("UPDATE business_clients SET full_name = '' WHERE id = (SELECT client_id FROM appointments WHERE id = :a)"),
                  {"a": sc["id"]})
    confirm(client, sc)
    shift(admin, sc["id"], 10)
    assert arrive(client, sc).status_code == 200
    assert "Mijoz Tasdiqsiz keldi" in notes(admin, uid(sc["master"]["tokens"]), "client_arrived")[0][1]


# ─── Telegram nusxasi (sql/090) ──────────────────────────────────────────────

def ready(client, superadmin, admin, link=True):
    """Xodimlari Telegram'ga ulangan salon, 10 daqiqadan keyingi bron; bron xabarlari allaqachon ketgan."""
    sl = salon(client, superadmin, admin, link=link)
    appointment, customer = book(client, sl)
    shift(admin, appointment, 10)
    flush(admin)
    return sl, {"id": appointment, "customer": customer}


def sent(outbox):
    return sorted(chat for chat, _ in outbox)


def tg_status(admin, user):
    return notes(admin, user, "client_arrived")[0][2].get("telegram")


def test_arrival_telegram_reaches_master_and_managers_once(client, superadmin, admin, outbox):
    sl, sc = ready(client, superadmin, admin)
    assert arrive(client, sc).json() == {"notified": True}
    assert arrive(client, sc).json() == {"notified": False}                 # takror bosish
    worker.send_staff_telegram()
    worker.send_staff_telegram()
    assert sent(outbox) == sorted(sl["chat"][k] for k in ("owner", "reception", "master"))     # aloqasiz usta — yo'q
    with admin.connect() as c:
        biz, master, slot, came = c.execute(text(
            "SELECT b.name, u.full_name, to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM.YYYY HH24:MI'), "
            "to_char(a.checked_in_at AT TIME ZONE b.timezone, 'HH24:MI') FROM appointments a "
            "JOIN businesses b ON b.id = a.business_id JOIN business_members m ON m.id = a.member_id "
            "JOIN users u ON u.id = m.user_id WHERE a.id = :a"), {"a": sc["id"]}).one()
    for _, msg in outbox:
        for part in (f"✅ Mijoz keldi — {came}", biz, master, "Aziza Karimova", sc["customer"]["user"]["phone"],
                     sl["service"]["name"], f"Bron vaqti: {slot}"):
            assert part in msg, (part, msg)
    assert tg_status(admin, sl["uid"]["owner"]) == "sent"


def test_arrival_survives_telegram_outage_and_block(client, superadmin, admin, outbox, monkeypatch):
    sl, sc = ready(client, superadmin, admin)
    with monkeypatch.context() as m:
        m.setattr(telegram_bot, "send_message", lambda *a, **k: False)
        assert arrive(client, sc).status_code == 200
        assert worker.send_staff_telegram() == 1
    due_now(admin)
    got = []

    def send(chat, msg, markup=None, **_):
        if chat == sl["chat"]["owner"]:
            raise telegram_bot.TelegramBlocked("403")
        got.append(chat)
        return True
    monkeypatch.setattr(telegram_bot, "send_message", send)
    worker.send_staff_telegram()
    due_now(admin)
    worker.send_staff_telegram()
    assert sorted(got) == sorted([sl["chat"]["reception"], sl["chat"]["master"]])              # bittadan, takrorsiz
    assert tg_status(admin, sl["uid"]["owner"]) == "blocked"
    assert len(notes(admin, sl["uid"]["owner"], "client_arrived")) == 1                        # panelda baribir bor


def test_arrival_works_without_telegram(client, superadmin, admin, outbox):
    sl, sc = ready(client, superadmin, admin, link=False)
    assert arrive(client, sc).json() == {"notified": True}
    worker.send_staff_telegram()
    assert outbox == [] and tg_status(admin, sl["uid"]["master"]) == "skipped"
    mine = client.get("/api/v1/notifications", headers=auth_header(sl["people"]["reception"])).json()
    assert [n["type"] for n in mine].count("client_arrived") == 1


def test_undone_arrival_is_not_announced_and_new_press_is(client, superadmin, admin, outbox):
    """Xabar ketmasidan belgi olib tashlandi — Telegram jim; mijoz qayta bossa — yangi xabar."""
    sl, sc = ready(client, superadmin, admin)
    assert arrive(client, sc).status_code == 200
    r = client.post(f"/api/v1/businesses/{sl['biz']['id']}/appointments/{sc['id']}/arrived",
                    headers=auth_header(sl["people"]["reception"]), json={"arrived": False})
    assert r.status_code == 200, r.text
    worker.send_staff_telegram()
    assert outbox == []
    assert arrive(client, sc).json() == {"notified": True}
    worker.send_staff_telegram()
    assert len(outbox) == 3


def test_arrival_phone_hidden_from_wrong_number_telegram(client, superadmin, admin, outbox):
    sl, sc = ready(client, superadmin, admin)
    with admin.begin() as c:
        c.execute(text("UPDATE user_identities SET tg_phone = '+998901112233' WHERE user_id = :u"), {"u": sl["uid"]["owner"]})
        c.execute(text("UPDATE business_clients SET full_name = '' WHERE id = "
                       "(SELECT client_id FROM appointments WHERE id = :a)"), {"a": sc["id"]})
    assert arrive(client, sc).status_code == 200
    worker.send_staff_telegram()
    by_chat, phone = dict(outbox), sc["customer"]["user"]["phone"]
    assert phone not in by_chat[sl["chat"]["owner"]] and phone in by_chat[sl["chat"]["master"]]
    assert "Aziza Karimova" in by_chat[sl["chat"]["master"]]                # kartada ism yo'q — profilidan
