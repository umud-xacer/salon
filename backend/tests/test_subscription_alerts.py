"""Obuna tugashi Super Admin botiga bildiriladi (sql/098): 3 kun qolganda va tugaganda, bir martadan."""
from sqlalchemy import text

from app import worker
from app.core.config import get_settings
from tests.conftest import create_business
from tests.test_business_signup import signup
from tests.test_superadmin_bot import MAIN, link, owner_db, tgm  # noqa: F401
from tests.test_social_auth import bot  # noqa: F401


def set_end(owner_db, bid, interval):
    with owner_db.begin() as c:
        c.execute(text(f"UPDATE businesses SET is_active = TRUE, subscription_ends_at = now() + interval '{interval}' "
                       "WHERE id = :b"), {"b": bid})


def name_of(owner_db, bid):
    with owner_db.begin() as c:
        return c.scalar(text("SELECT name FROM businesses WHERE id = :b"), {"b": bid})


def test_soon_then_expired_once_each(client, tgm, superadmin, owner_db):  # noqa: F811
    chat = link(client, MAIN)
    b = create_business(client, superadmin)
    name = name_of(owner_db, b["id"])
    set_end(owner_db, b["id"], "2 days")
    worker.subscription_alerts()
    sent = [t for t in tgm.texts(chat) if f"#{b['id']})" in t]
    assert len(sent) == 1 and "3 kun ichida" in sent[0] and name in sent[0]

    worker.subscription_alerts()                                     # takror yo'q
    assert len([t for t in tgm.texts(chat) if f"#{b['id']})" in t]) == 1

    set_end(owner_db, b["id"], "-1 hour")
    assert worker.expire_subscriptions() >= 1
    worker.subscription_alerts()
    sent = [t for t in tgm.texts(chat) if f"#{b['id']})" in t]
    assert len(sent) == 2 and "Obunasi tugadi" in sent[1] and "yashirildi" in sent[1]

    set_end(owner_db, b["id"], "1 day")                              # uzaytirildi, yana yaqinlashdi — yangi muddat uchun
    worker.subscription_alerts()
    assert len([t for t in tgm.texts(chat) if f"#{b['id']})" in t]) == 3


def test_trial_and_unlimited_are_skipped(client, tgm, bot, superadmin, owner_db):  # noqa: F811
    chat = link(client, MAIN)
    s = signup(client, __import__("tests.conftest", fromlist=["new_phone"]).new_phone())
    set_end(owner_db, s["business_id"], "1 day")                    # ariza holatida — trial_watch ishi
    free = create_business(client, superadmin)
    with owner_db.begin() as c:
        c.execute(text("UPDATE businesses SET subscription_ends_at = NULL WHERE id = :b"), {"b": free["id"]})
    worker.subscription_alerts()
    for bid in (s["business_id"], free["id"]):
        assert not [t for t in tgm.texts(chat) if f"#{bid})" in t]


def test_not_marked_when_nobody_got_it(client, tgm, superadmin, owner_db):  # noqa: F811
    chat = link(client, MAIN)
    b = create_business(client, superadmin)
    set_end(owner_db, b["id"], "2 days")
    tgm.fail = RuntimeError("tarmoq")
    assert worker.subscription_alerts() == 0
    tgm.fail = None
    worker.subscription_alerts()
    assert [t for t in tgm.texts(chat) if f"#{b['id']})" in t]


def test_no_token_no_messages(monkeypatch, owner_db):  # noqa: F811
    monkeypatch.setattr(get_settings(), "superadmin_bot_token", None)
    assert worker.subscription_alerts() == 0


def test_table_closed_to_api_and_worker_roles(owner_db):  # noqa: F811
    from sqlalchemy.exc import DBAPIError
    from app.db.session import api_session, worker_session
    import pytest
    for s in (api_session(None), worker_session()):
        with s as db, pytest.raises(DBAPIError):
            db.execute(text("SELECT * FROM subscription_alerts"))


def test_purge_auth_leftovers_keeps_recent(client, owner_db):  # noqa: F811
    from tests.conftest import new_phone, otp_login
    user = otp_login(client, new_phone())["user"]["id"]
    with owner_db.begin() as c:
        c.execute(text("INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at) VALUES "
                       "(:u, gen_random_uuid(), 'old-' || :u, now() - interval '40 days'), "
                       "(:u, gen_random_uuid(), 'mid-' || :u, now() - interval '5 days')"), {"u": user})
        c.execute(text("SET session_replication_role = replica"))   # tezlik cheklovi triggerini chetlab
        c.execute(text("INSERT INTO otp_codes (phone, code_hash, expires_at, created_at) VALUES "
                       "('+998900009999', 'x', now() - interval '3 days', now() - interval '3 days'), "
                       "('+998900009999', 'y', now() - interval '1 hour', now() - interval '1 hour')"))
        c.execute(text("SET session_replication_role = origin"))
    assert worker.purge_auth() >= 2
    with owner_db.begin() as c:
        left = c.execute(text("SELECT token_hash FROM refresh_tokens WHERE user_id = :u"), {"u": user}).scalars().all()
        otp = c.execute(text("SELECT code_hash FROM otp_codes WHERE phone = '+998900009999'")).scalars().all()
    assert f"old-{user}" not in left and f"mid-{user}" in left and len(left) >= 2      # yangi va 5 kunlik qoladi
    assert otp == ["y"]
