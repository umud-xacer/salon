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
from tests.conftest import auth_header
from tests.test_confirm_followup import admin, cats, notes, outbox, scenario  # noqa: F401  (fixture)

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
                        lambda chat, msg, markup=None: sent.append((chat, msg)) or True)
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
        got = [n.channel for n in conn.notifies(timeout=5, stop_after=1)]
    assert got == ["chronix_notify"]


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
