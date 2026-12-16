"""Super Admin Telegram boti: kirish, bo'limlar, ariza va lokatsiya tasdig'i, xabarlar (sql/093, app/api/v1/admin_bot.py)."""
import itertools

import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from app import worker
from app.core.config import get_settings
from app.services import telegram_bot
from tests.conftest import auth_header, create_business, new_phone
from tests.test_business_signup import signup
from tests.test_social_auth import bot  # noqa: F401

API = "/api/v1"
SECRET = "admin-bot-secret"
MAIN = "+998900000001"                                        # conftest dagi Super Admin
EXTRA = "+998977770001"
_ids = itertools.count(880_000_000)


@pytest.fixture()
def owner_db():
    eng = create_engine(get_settings().migration_database_url)
    yield eng
    eng.dispose()


class FakeTelegram:
    def __init__(self):
        self.calls, self.fail, self._mid = [], None, itertools.count(1000)

    def __call__(self, method, payload, *, admin=False):
        if not admin:
            return {}
        if self.fail:
            raise self.fail
        self.calls.append((method, payload))
        return {"message_id": next(self._mid)}

    def texts(self, chat, method="sendMessage"):
        return [p["text"] for m, p in self.calls if m == method and p.get("chat_id") == chat]

    def last(self, method):
        return next(p for m, p in reversed(self.calls) if m == method)


@pytest.fixture()
def tgm(monkeypatch, owner_db, bot):  # noqa: F811
    s = get_settings()
    monkeypatch.setattr(s, "superadmin_bot_token", SecretStr("999:ADMIN"))
    monkeypatch.setattr(s, "superadmin_bot_webhook_secret", SecretStr(SECRET))
    monkeypatch.setattr(s, "superadmin_2fa_phones", [EXTRA])
    with owner_db.begin() as c:
        c.execute(text("DELETE FROM superadmin_bot_admins"))
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_bot, "_call", fake)
    yield fake
    with owner_db.begin() as c:
        c.execute(text("DELETE FROM superadmin_bot_admins"))


def post(client, body, secret=SECRET):
    r = client.post(f"{API}/telegram/webhook/admin", headers={"X-Telegram-Bot-Api-Secret-Token": secret}, json=body)
    assert r.status_code == 200, r.text


def say(client, tg, text_=None, contact=None):
    m = {"message_id": 1, "chat": {"id": tg, "type": "private"}, "from": {"id": tg, "first_name": "Umid"}}
    post(client, {"update_id": 1, "message": m | ({"text": text_} if text_ else {}) | ({"contact": contact} if contact else {})})


def press(client, tg, data, shown="karta", mid=55):
    post(client, {"update_id": 1, "callback_query": {"id": "q", "from": {"id": tg, "first_name": "Umid"}, "data": data, "message": {
        "message_id": mid, "text": shown, "chat": {"id": tg, "type": "private"}}}})


def link(client, phone):
    tg = next(_ids)
    say(client, tg, contact={"phone_number": phone.lstrip("+"), "user_id": tg})
    return tg


def buttons(p):
    return [b.get("callback_data") for row in p["reply_markup"]["inline_keyboard"] for b in row]


def test_webhook_secret_required(client, tgm):
    for h in ({}, {"X-Telegram-Bot-Api-Secret-Token": "x"}):
        assert client.post(f"{API}/telegram/webhook/admin", headers=h, json={}).status_code == 403
    post(client, {"update_id": 1})
    get_settings().superadmin_bot_token, keep = None, get_settings().superadmin_bot_token
    try:
        r = client.post(f"{API}/telegram/webhook/admin", headers={"X-Telegram-Bot-Api-Secret-Token": SECRET}, json={})
        assert r.status_code == 403
    finally:
        get_settings().superadmin_bot_token = keep


def test_only_superadmin_numbers_get_in(client, tgm, superadmin, monkeypatch):
    tg = next(_ids)
    say(client, tg, "/start")
    assert "Raqamni yuborish" in tgm.texts(tg)[-1] and tgm.last("sendMessage")["reply_markup"]["keyboard"][0][0]["request_contact"]
    # Begona raqam; birovning kontakti (Super Admin raqami bo'lsa ham); qo'lda yozilgan raqam
    say(client, tg, contact={"phone_number": new_phone(), "user_id": tg})
    assert "ro'yxatida yo'q" in tgm.texts(tg)[-1]
    say(client, tg, contact={"phone_number": MAIN, "user_id": tg + 5})
    assert "o'zingizning" in tgm.texts(tg)[-1]
    say(client, tg, contact={"phone_number": MAIN})
    assert "o'zingizning" in tgm.texts(tg)[-1]
    say(client, tg, MAIN)
    assert "Raqamni yuborish" in tgm.texts(tg)[-1]
    for data in ("st", "sg:l", "do:bz:block:1"):
        press(client, tg, data)
        assert "Ruxsat yo'q" in tgm.last("answerCallbackQuery")["text"]
    assert not tgm.texts(tg, "editMessageText")

    # Ikkala ruxsatli raqam kiradi; ikkinchisi ulanganda birinchisiga xabar boradi
    a = link(client, MAIN)
    assert "tasdiqlandi" in tgm.texts(a)[-1] and tgm.last("sendMessage")["reply_markup"]["keyboard"][0][0]["text"] == "📝 Arizalar"
    b = link(client, EXTRA)
    assert "tasdiqlandi" in tgm.texts(b)[-1]
    assert "Telegram ulandi" in tgm.texts(a)[-1] and EXTRA not in tgm.texts(a)[-1]      # raqam yashirilgan

    # Raqam ro'yxatdan olinsa — kirish darhol yopiladi
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [])
    press(client, b, "st")
    assert "Ruxsat yo'q" in tgm.last("answerCallbackQuery")["text"]
    press(client, a, "st")
    assert "Statistika" in tgm.texts(a, "editMessageText")[-1]


def test_every_menu_section_opens(client, tgm, superadmin):
    create_business(client, superadmin, name="Bot <Salon> & Co")
    from app.api.v1.admin_bot import MENU, SECTIONS
    assert [t for row in MENU for t in row] == list(SECTIONS)
    a = link(client, EXTRA)
    for label in SECTIONS:
        n = len(tgm.texts(a))
        say(client, a, label)
        got = tgm.texts(a)
        assert len(got) == n + 1 and not got[-1].startswith("⚠️"), (label, got[-1])
        assert len(got[-1]) < 4096
        for d in (b for row in (tgm.last("sendMessage").get("reply_markup") or {}).get("inline_keyboard", []) for b in row):
            assert "url" in d or len(d["callback_data"].encode()) <= 64
    # Qidiruv, HTML belgilar buzilmaydi
    press(client, a, "ask:find_business")
    say(client, a, "bot <sal")
    assert "Bot &lt;" not in tgm.texts(a)[-1].split("Qidiruv")[0] and "bot &lt;sal" in tgm.texts(a)[-1]
    press(client, a, buttons(tgm.last("sendMessage"))[0])
    assert "Bot &lt;Salon&gt; &amp; Co" in tgm.texts(a, "editMessageText")[-1]
    press(client, a, "xx:1")
    assert "eskirgan" in tgm.last("answerCallbackQuery")["text"]


def test_signup_reaches_both_and_approve_once(client, tgm, superadmin, owner_db):
    a, b = link(client, MAIN), link(client, EXTRA)
    worker.send_superadmin_bot()                              # boshqa testlardan qolganlari
    s = signup(client, new_phone(), business_name="Yangi <Salon>")
    bid = s["business_id"]
    worker.send_superadmin_bot()
    for chat in (a, b):
        got = [t for t in tgm.texts(chat) if "Yangi &lt;Salon&gt;" in t]
        assert len(got) == 1 and "Dilnoza Karimova" in got[0] and "Qarshi" in got[0]
    assert f"sg:a:{bid}" in buttons(tgm.last("sendMessage"))
    worker.send_superadmin_bot()                              # ikkinchi marta ketmaydi
    assert sum("Yangi &lt;Salon&gt;" in t for t in tgm.texts(a)) == 1

    press(client, b, f"sg:a:{bid}", shown="Yangi <Salon>")
    assert "Tasdiqlandi" in tgm.texts(b, "editMessageText")[-1]
    row = next(x for x in client.get(f"{API}/superadmin/signups?status=trial", headers=auth_header(superadmin)).json()
               if x["business_id"] == bid)
    assert row["status"] == "trial"
    press(client, a, f"sg:a:{bid}")                           # ikkinchi telefon kech qoldi
    assert "allaqachon" in tgm.last("answerCallbackQuery")["text"]
    worker.send_superadmin_bot()                              # birinchi telefondagi xabar ham yangilanadi
    assert "Yangi &lt;Salon&gt;" in tgm.texts(a, "editMessageText")[-1] and "Tasdiqlandi" in tgm.texts(a, "editMessageText")[-1]
    # Jurnalda qaysi raqamdan bosilgani bor
    with owner_db.begin() as c:
        ch = c.execute(text("SELECT changes FROM audit_logs WHERE action = 'bot' AND business_id = :b"), {"b": bid}).scalar_one()
        assert c.execute(text("SELECT count(*) FROM superadmin_bot_notices WHERE ref_id = :b AND body IS NOT NULL"), {"b": bid}).scalar() == 0
    assert ch == {"what": "signup_approve", "phone": EXTRA}


def test_site_review_updates_bot_message(client, tgm, superadmin):
    a = link(client, MAIN)
    s1, s2 = (signup(client, new_phone(), business_name=n) for n in ("Saytda Tasdiq", "Saytda Rad"))
    worker.send_superadmin_bot()
    sa = auth_header(superadmin)
    assert client.post(f"{API}/superadmin/signups/{s1['business_id']}/approve", headers=sa, json={}).status_code == 204
    assert client.post(f"{API}/superadmin/signups/{s2['business_id']}/reject", headers=sa, json={"reason": "Soxta"}).status_code == 204
    worker.send_superadmin_bot()
    edits = tgm.texts(a, "editMessageText")
    assert any("Saytda Tasdiq" in t and "Tasdiqlandi" in t for t in edits)
    assert any("Saytda Rad" in t and "Rad etildi" in t and "Soxta" in t for t in edits)
    n = len(edits)
    worker.send_superadmin_bot()
    assert len(tgm.texts(a, "editMessageText")) == n
    # Rad etilgan (o'chgan) muassasaning bot xabari yopilgach bazada qolmaydi (sql/101)
    from sqlalchemy import create_engine
    eng = create_engine(get_settings().migration_database_url)
    with eng.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM superadmin_bot_notices WHERE business_id = :b"),
                        {"b": s2["business_id"]}) == 0
    eng.dispose()


def test_reject_with_preset_and_typed_reason(client, tgm, superadmin, bot):  # noqa: F811
    a = link(client, MAIN)
    s = signup(client, new_phone(), business_name="Rad Salon")
    bid = s["business_id"]
    press(client, a, f"sg:r:{bid}")                           # birinchi bosish hech narsani o'chirmaydi
    kb = [b["callback_data"] for row in tgm.last("editMessageReplyMarkup")["reply_markup"]["inline_keyboard"] for b in row]
    assert f"sg:r:{bid}:1" in kb and f"sg:t:{bid}" in kb
    assert any(x["business_id"] == bid for x in client.get(f"{API}/superadmin/signups", headers=auth_header(superadmin)).json())
    press(client, a, f"sg:t:{bid}")
    say(client, a, "📊 Statistika")                           # menyu bosilsa sabab kutish bekor bo'ladi
    say(client, a, "Bu sabab emas")
    assert any(x["business_id"] == bid for x in client.get(f"{API}/superadmin/signups", headers=auth_header(superadmin)).json())
    press(client, a, f"sg:t:{bid}")
    say(client, a, "Telefon noto'g'ri")
    assert "rad etildi" in tgm.texts(a)[-1]
    assert "Telefon noto'g'ri" in bot[-1][1] and bot[-1][0] == s["tg"]       # direktorga asosiy bot orqali
    audit = [r for r in client.get(f"{API}/superadmin/audit", headers=auth_header(superadmin)).json()
             if r["action"] == "delete" and r["entity_type"] == "business" and r["entity_id"] == bid]
    assert len(audit) == 1 and audit[0]["changes"]["note"] == "Telefon noto'g'ri"

    s = signup(client, new_phone(), business_name="Rad Salon 2")
    press(client, a, f"sg:r:{s['business_id']}:1")
    assert "to'liq emas" in tgm.texts(a, "editMessageText")[-1]


def test_location_review(client, tgm, superadmin, owner_db):
    a = link(client, MAIN)
    biz = create_business(client, superadmin, name="Joy Salon")
    h = auth_header(biz["owner"])

    def submit(street):
        r = client.patch(f"{API}/businesses/{biz['id']}/profile", headers=h, json={"address": street})
        assert r.status_code == 200, r.text
        with owner_db.begin() as c:
            return c.execute(text("SELECT id FROM business_location_requests WHERE business_id = :b"), {"b": biz["id"]}).scalar_one()

    def address():
        with owner_db.begin() as c:
            return c.execute(text("SELECT address FROM businesses WHERE id = :b"), {"b": biz["id"]}).scalar()

    old = submit("Birinchi 1")
    worker.send_superadmin_bot()
    assert "Joy Salon" in tgm.texts(a)[-1] and "Birinchi 1" in tgm.texts(a)[-1]
    rid = submit("Ikkinchi 2")                                 # direktor qayta yubordi: eski tugma yangi joyni tasdiqlamaydi
    press(client, a, f"lc:a:{old}")
    assert "allaqachon" in tgm.last("answerCallbackQuery")["text"] and address() != "Ikkinchi 2"
    worker.send_superadmin_bot()
    assert "o'zgargan" in tgm.texts(a, "editMessageText")[-1] and "Ikkinchi 2" in tgm.texts(a)[-1]
    press(client, a, f"lc:o:{rid}")
    press(client, a, f"lc:m:{rid}")
    assert tgm.last("sendLocation")["latitude"] == pytest.approx(41.2995)
    press(client, a, f"lc:a:{rid}")
    assert address() == "Ikkinchi 2"
    rid = submit("Uchinchi 3")
    press(client, a, f"lc:r:{rid}:2")
    assert address() == "Ikkinchi 2"
    req = client.get(f"{API}/businesses/{biz['id']}/profile", headers=h).json()["location_request"]
    assert req["status"] == "rejected" and "Manzil" in req["reject_reason"]


def test_block_stop_and_renew(client, tgm, superadmin, owner_db):
    a = link(client, MAIN)
    biz = create_business(client, superadmin, name="Amal Salon")
    bid = biz["id"]

    def get():
        return next(b for b in client.get(f"{API}/superadmin/businesses", headers=auth_header(superadmin)).json() if b["id"] == bid)

    press(client, a, f"bz:c:block:{bid}")
    assert get()["status"] == "active"                         # avval tasdiq so'raladi
    press(client, a, f"do:bz:block:{bid}")
    assert get()["status"] == "blocked" and "Bloklangan" in tgm.texts(a, "editMessageText")[-1]
    press(client, a, f"do:bz:unblock:{bid}")
    press(client, a, f"do:bz:stop:{bid}")
    assert get()["is_active"] is False
    press(client, a, f"do:bz:start:{bid}")
    assert get()["is_active"] is True

    before = get()["subscription_ends_at"]
    press(client, a, f"rn:{bid}:90")
    key = next(d for d in buttons(tgm.last("editMessageText")) if d.startswith("do:rn:") and ":p:" in d)
    assert len(key.encode()) <= 64
    press(client, a, key)
    after = get()["subscription_ends_at"]
    assert after != before and "uzaytirildi" in tgm.last("answerCallbackQuery")["text"]
    press(client, a, key)                                      # ikki marta bosildi: ikkinchi to'lov yozilmaydi
    assert get()["subscription_ends_at"] == after and "o'zgargan" in tgm.last("answerCallbackQuery")["text"]
    pays = client.get(f"{API}/superadmin/businesses/{bid}/subscription/payments", headers=auth_header(superadmin)).json()
    assert len(pays) == 1 and pays[0]["method"] == "payme" and pays[0]["days"] == 90

    owner = get()["owner_user_id"]
    press(client, a, f"do:us:block:{owner}")
    assert get()["owner_status"] == "blocked"
    press(client, a, f"do:us:unblock:{owner}")
    assert get()["owner_status"] == "active"
    with owner_db.begin() as c:
        sa_id = c.execute(text("SELECT id FROM users WHERE phone = :p"), {"p": MAIN}).scalar()
    press(client, a, f"do:us:block:{sa_id}")
    assert "bloklab bo'lmaydi" in tgm.last("answerCallbackQuery")["text"]


def test_unlink_and_logout(client, tgm, superadmin):
    a, b = link(client, MAIN), link(client, EXTRA)
    say(client, a, "🤖 Bot adminlari")
    assert buttons(tgm.last("sendMessage")) == [f"do:ad:{b}"]
    press(client, a, f"do:ad:{b}")
    press(client, b, "st")
    assert "Ruxsat yo'q" in tgm.last("answerCallbackQuery")["text"]
    say(client, a, "/chiqish")
    say(client, a, "📊 Statistika")
    assert "Raqamni yuborish" in tgm.texts(a)[-1]


def test_delivery_retries_and_blocked(client, tgm, superadmin, owner_db):
    a = link(client, MAIN)
    worker.send_superadmin_bot()
    bid = signup(client, new_phone(), business_name="Qayta Salon")["business_id"]

    def due_now():
        with owner_db.begin() as c:
            c.execute(text("UPDATE superadmin_bot_notices SET next_at = now() WHERE ref_id = :b"), {"b": bid})

    tgm.fail = telegram_bot.TelegramError("tarmoq")
    worker.send_superadmin_bot()
    tgm.fail = None
    worker.send_superadmin_bot()                              # hali vaqti kelmagan
    assert not any("Qayta Salon" in t for t in tgm.texts(a))
    due_now()
    worker.send_superadmin_bot()
    assert sum("Qayta Salon" in t for t in tgm.texts(a)) == 1

    # Yangi ariza worker'ni darhol uyg'otadi
    import psycopg
    from sqlalchemy.engine import make_url
    url = make_url(get_settings().migration_database_url).set(drivername="postgresql")
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute("LISTEN chronix_notify")
        bid = signup(client, new_phone(), business_name="Blok Salon")["business_id"]
        assert "superadmin_bot" in {n.payload for n in conn.notifies(timeout=2)}
    tgm.fail = telegram_bot.TelegramBlocked("403")
    worker.send_superadmin_bot()
    tgm.fail = None
    due_now()
    worker.send_superadmin_bot()
    assert not any("Blok Salon" in t for t in tgm.texts(a))


def test_tables_closed_for_app_roles(client, tgm, superadmin):
    from sqlalchemy.exc import DBAPIError

    from app.db.session import api_session, auth_session
    for make in (lambda: api_session(1), auth_session):
        for q in ("SELECT * FROM superadmin_bot_admins", "SELECT * FROM superadmin_bot_notices"):
            with make() as db, pytest.raises(DBAPIError):
                db.execute(text(q))
    with api_session(1) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT app.superadmin_bot_link(1, 1, :p, 'x', NULL)"), {"p": MAIN})


def test_token_not_logged():
    import logging
    assert logging.getLogger("httpx").level == logging.WARNING
