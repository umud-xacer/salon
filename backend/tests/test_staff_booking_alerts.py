"""Xodimga bron xabari telefon uyqu/fon holatida ham yetsin (sql/078, TZ 2026-12-11).

- mijoz bron qiladi -> mutaxassisga push (yuqori muhimlikdagi 'booking' kanali) + Telegram nusxasi (ulangan bo'lsa);
- Telegram nusxasi bir marta; mijozning o'z xabarlari Telegram'ga ketmaydi; ulanmagan xodim — faqat push;
- yangi xabar tushishi bilan pg_notify (worker darhol uyg'onadi);
- xodim o'z Telegram'ini ilovadan ulaydi: /me/telegram-link -> bot /start <nonce> -> kontakt -> raqam mos -> ulandi
  (raqam mos kelmagan holatlar: test_telegram_phone_check.py).
"""
import psycopg
import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app import worker
from app.core.config import get_settings
from app.services import push, telegram_bot
from tests.conftest import add_member, auth_header, new_phone, otp_login
from tests.test_confirm_followup import admin, cats, link_telegram, notes, outbox, scenario  # noqa: F401  (fixture)
from tests.test_schedule import ALL_WEEK, TZ, day_from_today, new_master, new_service

API = "/api/v1"
SECRET = "webhook-secret-0123456789"
HDR = {"X-Telegram-Bot-Api-Secret-Token": SECRET}


@pytest.fixture()
def bot(monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "telegram_bot_token", SecretStr("123:TEST"))
    monkeypatch.setattr(s, "telegram_bot_username", "ChronixTestBot")
    monkeypatch.setattr(s, "telegram_webhook_secret", SecretStr(SECRET))
    sent = []
    monkeypatch.setattr(telegram_bot, "send_message",
                        lambda chat, msg, markup=None, **_: sent.append((chat, msg)) or True)
    return sent


def tg_start(client, tg_id: int, arg: str):
    return client.post(f"{API}/telegram/webhook", headers=HDR, json={
        "update_id": 1, "message": {"message_id": 1, "chat": {"id": tg_id, "type": "private"},
                                    "from": {"id": tg_id, "first_name": "Usta"}, "text": f"/start {arg}"}})


def tg_contact(client, tg_id: int, phone: str, owner: int | None = None):
    """Foydalanuvchi bot'da «Raqamni yuborish» ni bosdi (owner — kontakt egasi, standart: o'zi)"""
    return client.post(f"{API}/telegram/webhook", headers=HDR, json={
        "update_id": 2, "message": {"message_id": 2, "chat": {"id": tg_id, "type": "private"},
                                    "from": {"id": tg_id, "first_name": "Usta"},
                                    "contact": {"phone_number": phone, "user_id": owner or tg_id, "first_name": "Usta"}}})


def test_new_booking_goes_to_master_push_and_telegram_once(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, admin=admin)
    master_uid = sc["master"]["tokens"]["user"]["id"]
    (note,) = notes(admin, master_uid, "booking_new")
    assert note.data["to"] == "staff"

    assert worker.send_staff_telegram() >= 1
    mine = [m for chat, m in outbox if chat == sc["chat"]]
    assert len(mine) == 1 and "Yangi bron" in mine[0] and "Mijoz Tasdiqsiz" in mine[0]
    assert "www.chronix.uz" in mine[0] and "ega." not in mine[0]          # xodim paneli, Super Admin emas

    # Qayta ishga tushsa — takrorlanmaydi
    worker.send_staff_telegram()
    assert len([1 for chat, _ in outbox if chat == sc["chat"]]) == 1

    # Mijoz bekor qilsa — ustaga Telegram'da ham "bekor qilindi"; mijozning o'z xabari Telegram'ga ketmaydi
    r = client.post(f"{API}/appointments/{sc['id']}/cancel", headers=auth_header(sc["customer"]), json={"reason": None})
    assert r.status_code == 200, r.text
    worker.send_staff_telegram()
    mine = [m for chat, m in outbox if chat == sc["chat"]]
    assert len(mine) == 2 and "bekor qilindi" in mine[1]


def test_unlinked_master_gets_push_only(client, superadmin, admin, outbox):
    sc = scenario(client, superadmin, telegram=False, admin=admin)
    before = len(outbox)
    assert worker.send_staff_telegram() >= 1             # egallandi, lekin Telegram'ga hech narsa ketmadi
    assert len(outbox) == before


def test_booking_push_uses_high_priority_channel():
    row = {"id": 1, "type": "booking_new", "title": "Yangi bron", "body": "Ali, 12.12 10:00",
           "data": {"appointment_id": 5, "to": "staff"}}
    (msg,) = push.build_messages({"token": "ExponentPushToken[x]", "platform": "android"}, row)
    assert msg["channelId"] == "booking" and msg["priority"] == "high" and msg["sound"] == "default"
    other = push.build_messages({"token": "t", "platform": "android"}, {**row, "type": "review_reply"})[0]
    assert other["channelId"] == "default"


def test_notification_insert_wakes_worker(client, superadmin, admin):
    url = make_url(get_settings().migration_database_url).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute("LISTEN chronix_notify")
        scenario(client, superadmin, telegram=False, admin=admin)       # bron -> notifications
        got = {n.payload for n in conn.notifies(timeout=2)}
    assert "" in got                                        # 'superadmin_bot' — ariza/lokatsiya signali (sql/093), bu emas


def test_staff_links_telegram_from_app(client, superadmin, admin, bot):
    sc = scenario(client, superadmin, telegram=False, admin=admin)
    master = auth_header(sc["master"]["tokens"])
    assert client.get(f"{API}/me/telegram", headers=master).json() == {
        "linked": False, "available": True, "status": "off", "phone": sc["master"]["tokens"]["user"]["phone"],
        "telegram_phone": None}

    r = client.post(f"{API}/me/telegram-link", headers=master)
    assert r.status_code == 200, r.text
    url = r.json()["url"]
    assert url.startswith("https://t.me/ChronixTestBot?start=")
    nonce = url.split("start=")[1]

    tg_id = 5_500_000_000 + sc["master"]["tokens"]["user"]["id"]
    assert tg_start(client, tg_id, nonce).status_code == 200
    assert bot[-1][0] == tg_id and "Raqamni yuborish" in bot[-1][1]          # avval raqam so'raladi
    assert client.get(f"{API}/me/telegram", headers=master).json()["linked"] is False
    # Telegram raqamni "+" siz yuborishi mumkin
    assert tg_contact(client, tg_id, sc["master"]["tokens"]["user"]["phone"].lstrip("+")).status_code == 200
    assert bot[-1][0] == tg_id and "Telegram ulandi" in bot[-1][1]
    assert client.get(f"{API}/me/telegram", headers=master).json()["linked"] is True

    # Havola bir martalik
    tg_start(client, tg_id + 1, nonce)
    assert "eskirgan" in bot[-1][1]

    # Endi yangi bron Telegram'ga ham keladi
    with admin.begin() as c:
        c.execute(text("UPDATE notifications SET tg_sent_at = now() WHERE tg_sent_at IS NULL"))
        c.execute(text("UPDATE appointments SET starts_at = starts_at + interval '1 hour', "
                       "ends_at = ends_at + interval '1 hour' WHERE id = :a"), {"a": sc["id"]})
    worker.send_staff_telegram()
    assert bot[-1][0] == tg_id and "vaqti o'zgardi" in bot[-1][1]


def test_telegram_link_needs_login_and_bot(client, monkeypatch):
    assert client.post(f"{API}/me/telegram-link").status_code == 401


def test_worker_listener_wakes_on_new_notification(client, superadmin, admin):
    """Worker o'z (app_worker) ulanishi bilan LISTEN qiladi va yangi bronda darhol uyg'onadi."""
    import time
    conn = worker._listener()
    assert conn is not None
    try:
        got, conn = worker._wait(conn, 0.2)               # hech narsa yo'q — vaqt tugadi
        assert got is False
        scenario(client, superadmin, telegram=False, admin=admin)
        t0 = time.monotonic()
        got, conn = worker._wait(conn, 10)
        assert got is True and time.monotonic() - t0 < 5
    finally:
        conn.close()


# ─── Mas'ullarga ham (sql/088) ──────────────────────────────────────────────────────────────────
def flush(admin):
    """Oldingi testlardan qolgan navbat xalaqit bermasin"""
    with admin.begin() as c:
        c.execute(text("UPDATE notifications SET tg_sent_at = coalesce(tg_sent_at, now()), tg_retry_at = NULL"))


def salon(client, superadmin, admin, category_id=None, link=True):
    """Muassasa: direktor, qabulxona, bron oladigan usta va boshqa usta; hammasining Telegram'i ulangan."""
    from tests.conftest import create_business
    biz = create_business(client, superadmin, **({"category_id": category_id} if category_id else {}))
    service = new_service(client, biz, duration=60)
    master, other = new_master(client, biz, service), new_master(client, biz, service)
    reception = add_member(client, biz, "receptionist")
    people = {"owner": biz["owner"], "reception": reception["tokens"], "master": master["tokens"], "other": other["tokens"]}
    uid = {k: v["user"]["id"] for k, v in people.items()}
    chat = {k: link_telegram(admin, v) for k, v in uid.items()} if link else {}
    flush(admin)
    return {"biz": biz, "service": service, "master": master, "people": people, "uid": uid, "chat": chat}


def book(client, sl, hour=10):
    customer = otp_login(client, new_phone(), "Aziza Karimova")
    r = client.post(f"{API}/appointments", headers=auth_header(customer), json={
        "member_id": sl["master"]["member"]["id"], "service_id": sl["service"]["id"],
        "starts_at": f"{day_from_today(sl['biz'], 1)}T{hour:02}:00:00{TZ}"})
    assert r.status_code == 201, r.text
    return r.json()["id"], customer


def tg_state(admin, user_id):
    with admin.connect() as c:
        return c.execute(text("SELECT data ->> 'telegram' AS status, (data ->> 'tries')::int AS tries, "
                              "tg_retry_at IS NOT NULL AS again FROM notifications WHERE user_id = :u "
                              "AND type = 'booking_new' ORDER BY id DESC LIMIT 1"), {"u": user_id}).one()


def due_now(admin):
    with admin.begin() as c:
        c.execute(text("UPDATE notifications SET tg_retry_at = now() WHERE tg_retry_at IS NOT NULL"))


@pytest.mark.parametrize("slug", ["barbershop", "dental", "ent", "face_care", "spa", "beauty_salon"])
def test_customer_booking_reaches_master_and_managers(client, superadmin, admin, outbox, cats, slug):
    sl = salon(client, superadmin, admin, cats[slug])
    appointment, customer = book(client, sl)
    worker.send_staff_telegram()
    worker.send_staff_telegram()                                       # takrorlanmaydi
    assert sorted(chat for chat, _ in outbox) == sorted(sl["chat"][k] for k in ("owner", "reception", "master"))
    with admin.connect() as c:
        biz_name, master_name = c.execute(text(
            "SELECT b.name, u.full_name FROM businesses b, users u WHERE b.id = :b AND u.id = :u"),
            {"b": sl["biz"]["id"], "u": sl["uid"]["master"]}).one()
        assert c.scalar(text("SELECT count(*) FROM audit_logs WHERE action = 'telegram_phone' AND entity_id = :a"),
                        {"a": appointment}) == 3                        # raqam kimga berilgani jurnalda
    day = "{2}.{1}.{0}".format(*str(day_from_today(sl["biz"], 1)).split("-"))
    for _, msg in outbox:
        for part in ("Yangi bron", biz_name, master_name, "Aziza Karimova", customer["user"]["phone"], f"{day} 10:00"):
            assert part in msg, (part, msg)
    # Ilova xabari ham bor; bron oladigan ustaga aloqasi yo'q usta bilmaydi
    for who in ("owner", "reception", "master"):
        assert len(notes(admin, sl["uid"][who], "booking_new")) == 1
    assert notes(admin, sl["uid"]["other"], "booking_new") == []
    assert master_name in notes(admin, sl["uid"]["owner"], "booking_new")[0].body


def test_owner_who_is_the_master_gets_one_message(client, superadmin, admin, outbox):
    from tests.conftest import create_business
    biz = create_business(client, superadmin)
    service = new_service(client, biz, duration=60)
    r = client.put(f"{API}/businesses/{biz['id']}/members/{biz['owner_member_id']}/services",
                   headers=auth_header(biz["owner"]), json={"services": [{"service_id": service["id"]}]})
    assert r.status_code in (200, 204), r.text
    assert client.put(f"{API}/businesses/{biz['id']}/members/{biz['owner_member_id']}/schedule",
                      headers=auth_header(biz["owner"]), json={"days": ALL_WEEK}).status_code == 200
    chat = link_telegram(admin, biz["owner"]["user"]["id"])
    with admin.begin() as c:
        c.execute(text("UPDATE business_members SET is_bookable = true WHERE id = :m"), {"m": biz["owner_member_id"]})
    flush(admin)
    book(client, {"biz": biz, "service": service, "master": {"member": {"id": biz["owner_member_id"]}}})
    worker.send_staff_telegram()
    assert [c for c, _ in outbox] == [chat]


def test_revoked_permission_means_no_message(client, superadmin, admin, outbox):
    sl = salon(client, superadmin, admin)
    with admin.begin() as c:
        c.execute(text("INSERT INTO member_permissions (member_id, permission_code, granted) "
                       "SELECT id, 'appointments.manage', false FROM business_members "
                       "WHERE user_id = :u"), {"u": sl["uid"]["reception"]})
    book(client, sl)
    worker.send_staff_telegram()
    assert sl["chat"]["reception"] not in [chat for chat, _ in outbox] and len(outbox) == 2


def test_nobody_linked_booking_and_in_app_notice_still_work(client, superadmin, admin, outbox):
    sl = salon(client, superadmin, admin, link=False)
    book(client, sl)
    worker.send_staff_telegram()
    assert outbox == []
    mine = client.get(f"{API}/notifications", headers=auth_header(sl["people"]["owner"])).json()
    assert [n["type"] for n in mine].count("booking_new") == 1
    assert tg_state(admin, sl["uid"]["owner"])[:] == ("skipped", 1, False)


def test_outage_is_retried_without_duplicates(client, superadmin, admin, outbox, monkeypatch):
    sl = salon(client, superadmin, admin)
    book(client, sl)
    with monkeypatch.context() as m:
        calls = []
        m.setattr(telegram_bot, "send_message", lambda chat, *a, **k: calls.append(chat) and False)
        assert worker.send_staff_telegram() == 1 and len(calls) == 1    # Telegram o'chiq: qolganlarini kutib o'tirmaydi
    due_now(admin)
    worker.send_staff_telegram()
    worker.send_staff_telegram()
    assert sorted(chat for chat, _ in outbox) == sorted(sl["chat"][k] for k in ("owner", "reception", "master"))
    assert {tg_state(admin, sl["uid"][k]).status for k in ("owner", "reception", "master")} == {"sent"}


def test_retries_end_and_worker_survives_any_error(client, superadmin, admin, outbox, monkeypatch):
    sl = scenario(client, superadmin, admin=admin)
    uid = sl["master"]["tokens"]["user"]["id"]
    with admin.begin() as c:                                           # faqat ustaning xabari qolsin
        c.execute(text("UPDATE notifications SET tg_sent_at = now(), tg_retry_at = NULL WHERE user_id <> :u"), {"u": uid})

    def broken(*a, **k):
        raise RuntimeError("tarmoq")
    monkeypatch.setattr(telegram_bot, "send_message", broken)
    for n in range(1, len(worker.TELEGRAM_RETRY_SECONDS) + 1):
        assert worker.send_staff_telegram() == 1
        assert tg_state(admin, uid)[:] == ("retry", n, True)
        due_now(admin)
    assert worker.send_staff_telegram() == 1
    assert tg_state(admin, uid).status == "failed" and tg_state(admin, uid).again is False
    assert worker.send_staff_telegram() == 0


def test_blocked_bot_does_not_stop_others(client, superadmin, admin, outbox, monkeypatch):
    sl = salon(client, superadmin, admin)
    book(client, sl)
    got = []

    def send(chat, msg, markup=None, **_):
        if chat == sl["chat"]["owner"]:
            raise telegram_bot.TelegramBlocked("403")
        got.append(chat)
        return True
    monkeypatch.setattr(telegram_bot, "send_message", send)
    worker.send_staff_telegram()
    assert sorted(got) == sorted([sl["chat"]["reception"], sl["chat"]["master"]])
    assert tg_state(admin, sl["uid"]["owner"])[:] == ("blocked", 1, False)


def test_wrong_number_telegram_never_gets_customer_phone(client, superadmin, admin, outbox):
    sl = salon(client, superadmin, admin)
    with admin.begin() as c:
        c.execute(text("UPDATE user_identities SET tg_phone = '+998901112233' WHERE user_id = :u"), {"u": sl["uid"]["owner"]})
    _, customer = book(client, sl)
    worker.send_staff_telegram()
    by_chat = dict(outbox)
    assert customer["user"]["phone"] not in by_chat[sl["chat"]["owner"]]
    assert customer["user"]["phone"] in by_chat[sl["chat"]["master"]]


def test_cancelled_before_delivery_is_not_announced_as_new(client, superadmin, admin, outbox):
    sl = salon(client, superadmin, admin)
    appointment, customer = book(client, sl)
    assert client.post(f"{API}/appointments/{appointment}/cancel", headers=auth_header(customer),
                       json={"reason": None}).status_code == 200
    worker.send_staff_telegram()
    assert [chat for chat, _ in outbox] == [sl["chat"]["master"]] and "bekor qilindi" in outbox[0][1]


def test_salon_made_booking_tells_only_the_master(client, superadmin, admin, outbox):
    """Qabulxona bron qo'shsa — ustaga xabar (telefonsiz mijoz ham); usta o'ziga qo'shsa — hech kimga."""
    sl = salon(client, superadmin, admin)
    url = f"{API}/businesses/{sl['biz']['id']}/reception/appointments"
    body = {"member_id": sl["master"]["member"]["id"], "service_id": sl["service"]["id"], "client_name": "Telefonsiz Mijoz",
            "starts_at": f"{day_from_today(sl['biz'], 1)}T12:00:00{TZ}"}
    r = client.post(url, headers=auth_header(sl["people"]["reception"]), json=body)
    assert r.status_code == 201, r.text
    worker.send_staff_telegram()
    assert [chat for chat, _ in outbox] == [sl["chat"]["master"]]
    assert "Telefonsiz Mijoz" in outbox[0][1] and "📞" not in outbox[0][1]

    r = client.post(url, headers=auth_header(sl["people"]["master"]),
                    json={**body, "starts_at": f"{day_from_today(sl['biz'], 1)}T15:00:00{TZ}"})
    assert r.status_code == 201, r.text
    worker.send_staff_telegram()
    assert len(outbox) == 1
