"""Telegram ulashda raqam Chronix profilidagi raqam bilan solishtiriladi (sql/082, TZ 2026-12-12)."""
import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.db.session import api_session
from app.services import auth_service
from tests.conftest import auth_header, new_phone, otp_login
from tests.test_staff_booking_alerts import API, bot, tg_contact, tg_start  # noqa: F401  (fixture)


@pytest.fixture()
def me(client):
    """Foydalanuvchi: sarlavha, id, raqam va ikkita Telegram hisobi (to'g'ri va begona raqamli)."""
    phone = new_phone()
    tokens = otp_login(client, phone, "Usta Raqam")
    uid = tokens["user"]["id"]
    return {"h": auth_header(tokens), "id": uid, "phone": phone, "tg": 6_100_000_000 + uid, "tg2": 6_200_000_000 + uid}


@pytest.fixture()
def admin():
    e = create_engine(os.environ["MIGRATION_DATABASE_URL"])
    yield e
    e.dispose()


def link(client, me) -> str:
    r = client.post(f"{API}/me/telegram-link", headers=me["h"])
    assert r.status_code == 200, r.text
    return r.json()["url"].split("start=")[1]


def status(client, me) -> dict:
    r = client.get(f"{API}/me/telegram", headers=me["h"])
    assert r.status_code == 200, r.text
    return r.json()


def legacy(admin, me, tg):
    """sql/078 bilan raqamsiz ulangan hisob"""
    with admin.begin() as c:
        c.execute(text("INSERT INTO user_identities (user_id, provider, subject, chat_id) VALUES (:u, 'telegram', :s, :c)"),
                  {"u": me["id"], "s": str(tg), "c": tg})


def test_other_number_is_not_linked_and_warned(client, me, bot):
    nonce = link(client, me)
    tg_start(client, me["tg2"], nonce)
    other = new_phone()
    tg_contact(client, me["tg2"], other)
    chat, msg = bot[-1]
    masked = auth_service.mask_phone(me["phone"])
    assert chat == me["tg2"] and "ulanmadi" in msg and other in msg and masked in msg and "qaytadan" in msg
    assert me["phone"] not in msg                       # havola begonaga tushgan bo'lsa, to'liq raqam ko'rinmasin
    st = status(client, me)
    assert (st["linked"], st["status"], st["phone"]) == (False, "off", me["phone"])
    assert st["telegram_phone"] == auth_service.mask_phone(other)

    tg_start(client, me["tg"], nonce)                    # ishlatilgan havola
    assert "eskirgan" in bot[-1][1]

    # To'g'ri raqamli akkauntdan qayta ulash — ogohlantirish yo'qoladi
    tg_start(client, me["tg"], link(client, me))
    tg_contact(client, me["tg"], me["phone"])
    st = status(client, me)
    assert (st["linked"], st["status"], st["telegram_phone"]) == (True, "ok", None)

    # Tasdiqlangan ulanishni begona raqam bilan urinish buzmaydi
    tg_start(client, me["tg2"], link(client, me))
    tg_contact(client, me["tg2"], other)
    assert "ulanmadi" in bot[-1][1]
    assert status(client, me)["status"] == "ok"


def test_same_link_reopened_in_right_account(client, me, bot):
    """Xato akkauntda ochib, raqam yubormasdan to'g'risiga o'tsa — shu havola ishlaydi; xato akkaunt endi ulay olmaydi."""
    nonce = link(client, me)
    tg_start(client, me["tg2"], nonce)
    tg_start(client, me["tg"], nonce)
    tg_contact(client, me["tg2"], me["phone"])
    assert status(client, me)["status"] == "off"
    tg_contact(client, me["tg"], me["phone"])
    assert status(client, me)["status"] == "ok"


def test_foreign_contact_card_is_rejected(client, me, bot):
    """Begona akkaunt to'g'ri raqamni kontakt kartochkasi qilib yuborsa ham ulanmaydi."""
    tg_start(client, me["tg2"], link(client, me))
    tg_contact(client, me["tg2"], me["phone"], owner=me["tg"])
    assert "o'zingizning raqamingizni" in bot[-1][1]
    assert status(client, me)["status"] == "off"


def test_legacy_link_unverified_then_mismatch_then_unlink(client, me, bot, admin):
    legacy(admin, me, me["tg2"])
    st = status(client, me)
    assert (st["linked"], st["status"]) == (True, "unverified")         # xabarlar to'xtamaydi, lekin tasdiq so'raladi

    other = new_phone()
    tg_start(client, me["tg2"], link(client, me))
    tg_contact(client, me["tg2"], other)
    assert "ulangan, lekin raqamlar mos kelmadi" in bot[-1][1] and "uzish" in bot[-1][1]
    st = status(client, me)
    assert (st["linked"], st["status"], st["telegram_phone"]) == (False, "mismatch", auth_service.mask_phone(other))

    # Kirish kodi boshqa raqamli Telegram'ga yuborilmaydi
    with admin.connect() as c:
        assert c.execute(text("SELECT tg_phone FROM user_identities WHERE user_id = :u"), {"u": me["id"]}).scalar() == other
    n = len(bot)
    assert client.post(f"{API}/auth/otp/request", json={"phone": me["phone"]}).status_code == 200
    assert len(bot) == n

    assert client.delete(f"{API}/me/telegram", headers=me["h"]).status_code == 204
    st = status(client, me)
    assert (st["linked"], st["status"], st["telegram_phone"]) == (False, "off", None)
    assert client.delete(f"{API}/me/telegram", headers=me["h"]).status_code == 204        # takror — xato emas


def test_legacy_link_confirmed_by_same_account(client, me, bot, admin):
    legacy(admin, me, me["tg"])
    tg_start(client, me["tg"], link(client, me))
    tg_contact(client, me["tg"], me["phone"])
    assert status(client, me)["status"] == "ok"


def test_unlink_cancels_open_request(client, me, bot):
    tg_start(client, me["tg"], link(client, me))
    assert client.delete(f"{API}/me/telegram", headers=me["h"]).status_code == 204
    tg_contact(client, me["tg"], me["phone"])
    assert "Ulash havolasi eskirgan" in bot[-1][1]
    assert status(client, me)["status"] == "off"


def test_link_request_never_becomes_login(client, me, bot):
    """Ulash havolasi bilan tizimga kirib bo'lmaydi (kirish so'rovi bilan aralashmaydi)."""
    nonce = link(client, me)
    tg_start(client, me["tg"], nonce)
    for phone in (None, me["phone"]):
        if phone:
            tg_contact(client, me["tg"], phone)
        r = client.post(f"{API}/auth/telegram/poll", json={"nonce": nonce})
        assert "access_token" not in r.text, r.text


def test_telegram_login_marks_phone_verified(client, me, bot):
    nonce = client.post(f"{API}/auth/telegram/start", json={}).json()["nonce"]
    tg_start(client, me["tg"], nonce)
    tg_contact(client, me["tg"], me["phone"])
    r = client.post(f"{API}/auth/telegram/poll", json={"nonce": nonce})
    assert r.status_code == 200 and "access_token" in r.text, r.text
    assert status(client, me)["status"] == "ok"


def test_superadmin_cannot_unlink_and_api_role_has_no_bot_functions(client, superadmin, me):
    assert client.delete(f"{API}/me/telegram", headers=auth_header(superadmin)).status_code == 403
    assert client.delete(f"{API}/me/telegram").status_code == 401
    for sql in ("SELECT * FROM app.telegram_link_contact(1, '+998901234567')", "SELECT app.telegram_link_open('x', 1, 1)"):
        with api_session(me["id"]) as db, pytest.raises(DBAPIError) as e:
            db.execute(text(sql))
        assert e.value.orig.sqlstate == "42501"


def test_migration_backfill_rule(admin, me):
    """082: kontakt bilan kirganlar — tasdiqlangan; 078 havolasi bilan ulanganlar (jurnalda bir xil vaqt) — yo'q."""
    from pathlib import Path
    sql = (Path(__file__).resolve().parents[1] / "sql" / "082_telegram_phone_check.sql").read_text(encoding="utf-8")
    update = sql[sql.index("UPDATE user_identities i SET tg_phone = u.phone"):]
    update = update[:update.index(";")]
    with admin.connect() as c:
        ins = text("INSERT INTO user_identities (user_id, provider, subject, chat_id) VALUES (:u, 'telegram', :s, 1)")
        get = text("SELECT tg_phone FROM user_identities WHERE user_id = :u")
        c.execute(ins, {"u": me["id"], "s": str(me["tg"])})
        sp = c.begin_nested()
        c.execute(text(update))
        assert c.execute(get, {"u": me["id"]}).scalar() == me["phone"]
        sp.rollback()
        c.execute(text("INSERT INTO audit_logs (user_id, action, entity_type) VALUES (:u, 'telegram_linked', 'user')"), {"u": me["id"]})
        c.execute(text(update))
        assert c.execute(get, {"u": me["id"]}).scalar() is None
        c.rollback()
