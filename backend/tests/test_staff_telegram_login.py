"""Xodim Telegram orqali kiradi va @bot'da ulanadi (TZ 2026-12-15).

- direktor telefon + parol bilan qo'shgan xodim: parol bilan kiradi -> chiqadi -> Telegram bilan kiradi; parol ham qoladi;
- boshqa raqamli Telegram, bloklangan yoki ishdan bo'shagan xodim — tushunarli rad, yangi hisob yaratilmaydi;
- botga ilovasiz /start -> raqam: faol xodim ulanadi; mijoz, begona raqam va Super Admin ulanmaydi;
- mijoz bron qilsa — xodimga ilova xabari ham, Telegram ham.
"""
import pytest
from sqlalchemy import text

from app import worker
from app.core.config import get_settings
from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login
from tests.test_confirm_followup import admin  # noqa: F401  (fixture)
from tests.test_schedule import new_master, new_service
from tests.test_social_auth import _tg_poll_panel
from tests.test_staff_booking_alerts import API, book, bot, flush, tg_contact, tg_start, tg_state  # noqa: F401


STAFF_PASSWORD = "Xodim2026parol"


def password_login(client, phone):
    return client.post(f"{API}/auth/login", json={"phone": phone, "password": STAFF_PASSWORD})


def linked(client, tokens) -> dict:
    return client.get(f"{API}/me/telegram", headers=auth_header(tokens)).json()


def identity(admin, tg_id):
    with admin.connect() as c:
        return c.execute(text("SELECT user_id, chat_id, tg_phone FROM user_identities "
                              "WHERE provider = 'telegram' AND subject = :s"), {"s": str(tg_id)}).first()


def direct(client, tg_id, phone):
    """Ilovasiz: botni ochdi, Start bosdi va raqamini yubordi"""
    assert client.post(f"{API}/telegram/webhook", headers={"X-Telegram-Bot-Api-Secret-Token": "webhook-secret-0123456789"},
                       json={"update_id": 1, "message": {"message_id": 1, "chat": {"id": tg_id, "type": "private"},
                             "from": {"id": tg_id, "first_name": "Usta"}, "text": "/start"}}).status_code == 200
    assert tg_contact(client, tg_id, phone.lstrip("+")).status_code == 200


def test_password_then_logout_then_telegram_login(client, superadmin, bot):
    biz = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")
    phone = staff["tokens"]["user"]["phone"]
    r = client.post(f"{API}/businesses/{biz['id']}/members/{staff['member']['id']}/password",
                    headers=auth_header(biz["owner"]), json={"new_password": STAFF_PASSWORD})
    assert r.status_code == 204, r.text
    first = password_login(client, phone)
    assert first.status_code == 200, first.text
    assert client.post(f"{API}/auth/logout", json={"refresh_token": first.json()["refresh_token"]}).status_code in (200, 204)
    assert client.post(f"{API}/auth/refresh",
                       json={"refresh_token": first.json()["refresh_token"]}).status_code == 401

    r = _tg_poll_panel(client, phone)[1]
    assert r.status_code == 200, r.text
    login = r.json()["login"]
    assert login["user"]["id"] == first.json()["user"]["id"] and login["is_new"] is False
    assert client.get(f"{API}/auth/me", headers=auth_header(login)).json()["workspace"] == "business"
    assert linked(client, login)["status"] == "ok"                     # bron xabarlari uchun ham shu zahoti ulandi
    assert password_login(client, phone).status_code == 200            # parol bilan kirish saqlanadi


def test_wrong_blocked_and_dismissed_are_refused_clearly(client, superadmin, bot, admin):
    biz = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")
    phone = staff["tokens"]["user"]["phone"]

    stranger = new_phone()
    r = _tg_poll_panel(client, stranger)[1]
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_linked"
    with admin.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM users WHERE phone = :p"), {"p": stranger}) == 0

    with admin.begin() as c:
        c.execute(text("UPDATE users SET status = 'blocked' WHERE phone = :p"), {"p": phone})
    r = _tg_poll_panel(client, phone)[1]
    assert r.status_code == 403 and r.json()["detail"]["code"] == "user_blocked"

    with admin.begin() as c:
        c.execute(text("UPDATE users SET status = 'active' WHERE phone = :p"), {"p": phone})
        c.execute(text("UPDATE business_members SET is_active = false WHERE id = :m"), {"m": staff["member"]["id"]})
    r = _tg_poll_panel(client, phone)[1]
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_linked"


def test_staff_links_by_opening_the_bot(client, superadmin, bot, admin):
    biz = create_business(client, superadmin)
    service = new_service(client, biz, duration=60)
    master = new_master(client, biz, service)
    uid, tg_id = master["tokens"]["user"]["id"], 6_100_000_000 + master["tokens"]["user"]["id"]
    direct(client, tg_id, master["tokens"]["user"]["phone"])
    assert "Raqamni yuborish" in bot[-2][1] and "Telegram ulandi" in bot[-1][1]
    assert linked(client, master["tokens"])["status"] == "ok"
    assert identity(admin, tg_id)[:] == (uid, tg_id, master["tokens"]["user"]["phone"])

    # Mijoz bron qildi: xodimga ilova xabari ham, Telegram ham
    flush(admin)
    book(client, {"biz": biz, "service": service, "master": master})
    unread = client.get(f"{API}/notifications?unread=true", headers=auth_header(master["tokens"])).json()
    assert [n["type"] for n in unread] == ["booking_new"]
    worker.send_staff_telegram()
    mine = [m for chat, m in bot if chat == tg_id and "🕒" in m]
    assert len(mine) == 1 and tg_state(admin, uid).status == "sent"


def test_bot_does_not_link_strangers_customers_or_dismissed(client, superadmin, bot, admin):
    biz = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")
    customer = otp_login(client, new_phone(), "Mijoz")
    with admin.begin() as c:
        c.execute(text("UPDATE business_members SET is_active = false WHERE id = :m"), {"m": staff["member"]["id"]})
    for n, phone in enumerate((new_phone(), customer["user"]["phone"], staff["tokens"]["user"]["phone"])):
        tg_id = 6_200_000_000 + customer["user"]["id"] * 10 + n
        direct(client, tg_id, phone)
        assert "topilmadi" in bot[-1][1] and identity(admin, tg_id) is None

    # Super Admin bu bot orqali ulanmaydi — uning alohida boti bor
    tg_id = 6_300_000_000 + customer["user"]["id"]
    direct(client, tg_id, superadmin["user"]["phone"])
    assert identity(admin, tg_id) is None

    # Birovning kontaktini yuborib xodim o'rniga ulanib bo'lmaydi
    active = add_member(client, biz, "staff")["tokens"]
    tg_contact(client, tg_id, active["user"]["phone"], owner=tg_id + 1)
    assert "o'zingizning" in bot[-1][1] and linked(client, active)["status"] == "off"


def test_expired_link_request_does_not_block_direct_linking(client, superadmin, bot, admin):
    biz = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")["tokens"]
    tg_id = 6_400_000_000 + staff["user"]["id"]
    url = client.post(f"{API}/me/telegram-link", headers=auth_header(staff)).json()["url"]
    tg_start(client, tg_id, url.split("start=")[1])
    with admin.begin() as c:
        c.execute(text("UPDATE telegram_logins SET expires_at = now() - interval '1 minute' WHERE link_user_id = :u"),
                  {"u": staff["user"]["id"]})
    direct(client, tg_id, staff["user"]["phone"])
    assert "Telegram ulandi" in bot[-1][1] and linked(client, staff)["status"] == "ok"
