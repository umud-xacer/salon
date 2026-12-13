"""Super Admin kirdi -> panelga yoziladi va ikkala raqam Telegram'iga xabar (sql/083_pending_lock_login_notice.sql)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import worker
from app.core.config import get_settings
from app.db.session import api_session, auth_session
from app.services import telegram_bot
from app.services.auth_service import device_name
from tests.conftest import auth_header, create_business, otp_login
from tests.test_social_auth import HDR, _tg_ids, bot, tg_update  # noqa: F401
from tests.test_superadmin_2fa import API, PHONE, code_from, link_other, link_telegram, login, owner_db, twofa  # noqa: F401

EXTRA = "+998200104777"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


@pytest.fixture(autouse=True)
def clean(owner_db):
    def wipe():
        with owner_db.begin() as c:
            c.execute(text("DELETE FROM notifications WHERE type IN ('superadmin_login', 'superadmin_attempt')"))
            c.execute(text("DELETE FROM user_identities WHERE user_id IN (SELECT id FROM users WHERE phone = :p)"), {"p": EXTRA})
    wipe()
    yield
    wipe()


def enter(client, bot, target=None):
    """Parol + kod. target — bir nechta raqam bo'lsa qaysi biriga."""
    ch = login(client, **{"User-Agent": CHROME}).json()
    if target is not None:
        assert client.post(f"{API}/auth/2fa/resend", json={"challenge": ch["challenge"], "target": target}).status_code == 200
    r = client.post(f"{API}/auth/2fa/verify", json={"challenge": ch["challenge"], "code": code_from(bot)},
                    headers={"User-Agent": CHROME})
    assert r.status_code == 200, r.text
    return r.json()


def alerts(client, tokens):
    return client.get(f"{API}/superadmin/login-alerts", headers=auth_header(tokens)).json()


def test_login_goes_to_both_numbers_and_panel(client, twofa, bot, monkeypatch):
    _, own = link_telegram(client)
    other = link_other(client, EXTRA)
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA])
    tokens = enter(client, bot, target=1)
    assert worker.send_superadmin_logins() == 1
    got = {chat: msg for chat, msg in bot[-2:]}
    assert set(got) == {own, other}                           # kod bittasiga, xabar ikkalasiga
    for msg in got.values():
        assert "Super Admin paneliga kirildi" in msg and "Chrome, Windows" in msg and "+998 ** *** 47 77" in msg
    n = len(bot)
    assert worker.send_superadmin_logins() == 0 and len(bot) == n          # bir marta

    out = alerts(client, tokens)
    assert out["phones"] == [{"phone": "+998 ** *** 00 01", "status": "ok"}, {"phone": "+998 ** *** 47 77", "status": "ok"}]
    (item,) = out["items"]
    assert item["unread"] is True and item["device"] == "Chrome, Windows" and item["code_to"] == "+998 ** *** 47 77"
    assert [d["status"] for d in item["telegram"]] == ["sent", "sent"]
    h = auth_header(tokens)
    assert client.get(f"{API}/superadmin/login-alerts/count", headers=h).json() == {"unread": 1}
    assert client.post(f"{API}/superadmin/login-alerts/read", headers=h).status_code == 204
    assert client.get(f"{API}/superadmin/login-alerts/count", headers=h).json() == {"unread": 0}


def test_refresh_and_wrong_code_are_not_logins(client, twofa, bot, owner_db):
    link_telegram(client)
    tokens = enter(client, bot)
    r = client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    ch = login(client).json()
    wrong = "000000" if code_from(bot) != "000000" else "111111"
    assert client.post(f"{API}/auth/2fa/verify", json={"challenge": ch["challenge"], "code": wrong}).status_code == 401
    with owner_db.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM notifications WHERE type = 'superadmin_login'")) == 1


def test_unlinked_and_failed_numbers_are_reported_not_blocking(client, twofa, bot, monkeypatch):
    _, own = link_telegram(client)
    otp_login(client, EXTRA)                                       # hisob bor, Telegram yo'q
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA, "+998901112299"])
    tokens = enter(client, bot)                                  # kirish baribir ishlaydi
    monkeypatch.setattr(telegram_bot, "send_message", lambda *a, **k: False)
    assert worker.send_superadmin_logins() == 1
    out = alerts(client, tokens)
    assert [p["status"] for p in out["phones"]] == ["ok", "off", "no_account"]
    assert [d["status"] for d in out["items"][0]["telegram"]] == ["retry", "off", "no_account"]


def due_now(owner_db):
    with owner_db.begin() as c:
        c.execute(text("UPDATE notifications SET tg_retry_at = now() WHERE type = 'superadmin_login' AND tg_retry_at IS NOT NULL"))


def test_temporary_error_is_retried_only_for_the_missing_number(client, twofa, bot, monkeypatch, owner_db):
    _, own = link_telegram(client)
    other = link_other(client, EXTRA)
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA])
    tokens = enter(client, bot, target=0)
    got, down = [], [True]

    def send(chat, msg, markup=None, **_):
        got.append(chat)
        return not (chat == other and down[0])
    monkeypatch.setattr(telegram_bot, "send_message", send)
    statuses = lambda: [d["status"] for d in alerts(client, tokens)["items"][0]["telegram"]]
    assert worker.send_superadmin_logins() == 1 and statuses() == ["sent", "retry"]
    assert worker.send_superadmin_logins() == 0                    # kutish vaqti kelmagan
    due_now(owner_db)
    down[0] = False
    assert worker.send_superadmin_logins() == 1 and statuses() == ["sent", "sent"]
    assert got == [own, other, other]                              # yetgan raqamga ikkinchi marta bormadi
    due_now(owner_db)
    assert worker.send_superadmin_logins() == 0


def test_retries_end_and_worker_crash_does_not_lose_the_alert(client, twofa, bot, monkeypatch, owner_db):
    link_telegram(client)
    tokens = enter(client, bot)
    with owner_db.begin() as c:                                    # worker egalladi-yu, natija yozmay to'xtadi
        assert c.execute(text("SELECT * FROM app.claim_superadmin_login()")).first() is not None
    assert worker.send_superadmin_logins() == 0
    monkeypatch.setattr(telegram_bot, "send_message", lambda *a, **k: False)
    for _ in worker.TELEGRAM_RETRY_SECONDS:
        due_now(owner_db)
        assert worker.send_superadmin_logins() == 1
    assert alerts(client, tokens)["items"][0]["telegram"][0]["status"] == "failed"
    due_now(owner_db)
    assert worker.send_superadmin_logins() == 0


def test_blocked_bot_is_named_and_not_retried(client, twofa, bot, monkeypatch, owner_db):
    link_telegram(client)
    tokens = enter(client, bot)

    def blocked(*a, raise_blocked=False, **k):
        if raise_blocked:
            raise telegram_bot.TelegramBlocked("403")
        return False
    monkeypatch.setattr(telegram_bot, "send_message", blocked)
    assert worker.send_superadmin_logins() == 1
    assert alerts(client, tokens)["items"][0]["telegram"][0]["status"] == "blocked"
    due_now(owner_db)
    assert worker.send_superadmin_logins() == 0
    url = f"{API}/superadmin/login-alerts/phones"
    assert client.post(f"{url}/0/test", headers=auth_header(tokens)).json() == {"status": "blocked"}
    assert login(client).json()["detail"]["code"] == "telegram_blocked"          # kod ham yetmaydi — sababi aytiladi


@pytest.mark.parametrize("code,body,kind", [
    (403, "Forbidden: bot was blocked by the user", telegram_bot.TelegramBlocked),
    (400, "Bad Request: chat not found", telegram_bot.TelegramBlocked),
    (429, "Too Many Requests", telegram_bot.TelegramError), (502, "Bad Gateway", telegram_bot.TelegramError)])
def test_telegram_errors_are_told_apart(monkeypatch, code, body, kind):
    import httpx
    from pydantic import SecretStr
    monkeypatch.setattr(get_settings(), "telegram_bot_token", SecretStr("1:T"))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(code, json={"ok": False, "description": body}))
    with pytest.raises(telegram_bot.TelegramError) as e:
        telegram_bot._call("sendMessage", {})
    assert type(e.value) is kind
    assert telegram_bot.send_message(1, "x") is False


def test_test_message(client, twofa, bot, monkeypatch, superadmin):
    _, own = link_telegram(client)
    otp_login(client, EXTRA)
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA])
    h = auth_header(superadmin)
    url = f"{API}/superadmin/login-alerts/phones"
    assert client.post(f"{url}/0/test", headers=h).json() == {"status": "sent"} and bot[-1][0] == own
    assert client.post(f"{url}/1/test", headers=h).json()["detail"]["code"] == "telegram_not_linked"
    assert client.post(f"{url}/9/test", headers=h).status_code == 404


def test_failed_attempts_are_listed_without_telegram(client, twofa, bot, owner_db):
    link_telegram(client)
    assert client.post(f"{API}/auth/login", json={"phone": PHONE, "password": "Xato12345"}).status_code == 401
    ch = login(client).json()
    wrong = "000000" if code_from(bot) != "000000" else "111111"
    for _ in range(3):
        client.post(f"{API}/auth/2fa/verify", json={"challenge": ch["challenge"], "code": wrong})
    with owner_db.begin() as c:
        c.execute(text("UPDATE users SET locked_until = NULL WHERE phone = :p"), {"p": PHONE})
    tokens = enter(client, bot)
    n = len(bot)
    worker.send_superadmin_logins()
    assert len(bot) == n + 1                                         # faqat haqiqiy kirish haqida
    out = alerts(client, tokens)
    assert [a["reason"] for a in out["attempts"]] == ["locked", "wrong_code", "wrong_code", "wrong_password"]
    assert len(out["items"]) == 1 and out["items"][0]["expired"] is False


def test_error_on_one_number_does_not_stop_the_other(client, twofa, bot, monkeypatch):
    _, own = link_telegram(client)
    other = link_other(client, EXTRA)
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA])
    tokens = enter(client, bot, target=0)
    got = []

    def send(chat, msg, markup=None, **_):
        if chat == own:
            raise ValueError("kutilmagan javob")
        got.append(chat)
        return True
    monkeypatch.setattr(telegram_bot, "send_message", send)
    assert worker.send_superadmin_logins() == 1 and got == [other]
    assert [d["status"] for d in alerts(client, tokens)["items"][0]["telegram"]] == ["retry", "sent"]


def test_link_second_number_from_panel(client, twofa, bot, monkeypatch):
    link_telegram(client)
    otp_login(client, EXTRA)
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA, "+998901112299"])
    tokens = enter(client, bot)
    h = auth_header(tokens)
    url = f"{API}/superadmin/login-alerts/phones"
    nonce = client.post(f"{url}/1/link", headers=h).json()["url"].split("start=")[1]
    # Boshqa raqamli Telegram ochsa — bog'lanmaydi
    stranger, right = next(_tg_ids), next(_tg_ids)
    for tg, phone in ((stranger, "+998901234599"), (right, EXTRA)):
        client.post(f"{API}/telegram/webhook", headers=HDR, json=tg_update(tg, text_=f"/start {nonce}"))
        client.post(f"{API}/telegram/webhook", headers=HDR, json=tg_update(tg, contact={
            "phone_number": phone.lstrip("+"), "user_id": tg, "first_name": "X"}))
        if tg == stranger:
            assert alerts(client, tokens)["phones"][1]["status"] == "off"
            nonce = client.post(f"{url}/1/link", headers=h).json()["url"].split("start=")[1]
    assert alerts(client, tokens)["phones"][1]["status"] == "ok"
    assert client.post(f"{url}/2/link", headers=h).json()["detail"]["code"] == "no_account"
    assert client.post(f"{url}/9/link", headers=h).status_code == 404


def test_mismatched_telegram_gets_neither_code_nor_notice(client, twofa, bot, monkeypatch, owner_db):
    _, own = link_telegram(client)
    other = link_other(client, EXTRA)
    with owner_db.begin() as c:
        c.execute(text("UPDATE user_identities SET tg_phone = '+998901234598' WHERE subject = :s"), {"s": str(other)})
    monkeypatch.setattr(get_settings(), "superadmin_2fa_phones", [EXTRA])
    ch = login(client).json()
    assert ch["targets"] == ["+998 ** *** 00 01"]
    r = client.post(f"{API}/auth/2fa/verify", json={"challenge": ch["challenge"], "code": code_from(bot)})
    n = len(bot)
    worker.send_superadmin_logins()
    assert [c for c, _ in bot[n:]] == [own]
    assert alerts(client, r.json())["phones"][1]["status"] == "mismatch"


def test_only_superadmin_and_only_auth_role(client, superadmin, owner_db):
    biz = create_business(client, superadmin)
    uid = biz["owner"]["user"]["id"]
    with owner_db.connect() as c:                                   # oddiy kirish yozilmaydi
        assert c.scalar(text("SELECT count(*) FROM notifications WHERE type = 'superadmin_login' AND user_id = :u"), {"u": uid}) == 0
    assert client.get(f"{API}/superadmin/login-alerts", headers=auth_header(biz["owner"])).status_code == 403
    assert client.post(f"{API}/superadmin/login-alerts/phones/0/link", headers=auth_header(biz["owner"])).status_code == 403
    with auth_session() as db, pytest.raises(DBAPIError):           # boshqa odam nomiga yozib bo'lmaydi
        db.execute(text("SELECT app.superadmin_login_notice(:u, NULL, 'x', NULL)"), {"u": uid})
    for sql in ("SELECT app.superadmin_login_notice(1, NULL, 'x', NULL)", "SELECT * FROM app.claim_superadmin_login()",
                "SELECT * FROM app.superadmin_login_targets(1, '{}')", "SELECT app.superadmin_login_sent(1, '[]')",
                "SELECT app.superadmin_attempt_notice(1, NULL, 'x', 'locked')"):
        with api_session(uid) as db, pytest.raises(DBAPIError):
            db.execute(text(sql))


def test_device_name():
    assert device_name(CHROME) == "Chrome, Windows"
    assert device_name("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Safari/604.1") == "Safari, iPhone"
    assert device_name("curl/8.0") == "curl/8.0" and device_name(None) is None
