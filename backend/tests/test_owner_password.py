"""Direktor o'z parolini almashtiradi, Super Admin buni jurnal va muassasa ma'lumotida ko'radi (sql/091, 097)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import api_session, auth_session
from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login

API = "/api/v1"
OLD, NEW = "Boshlang1ch2026", "OzimningParolim77"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/142.0 Safari/537.36"


def login(client, phone, password):
    return client.post(f"{API}/auth/login", json={"phone": phone, "password": password})


def change(client, tokens, old, new):
    return client.post(f"{API}/auth/password", headers=auth_header(tokens) | {"User-Agent": UA},
                       json={"old_password": old, "new_password": new})


def journal(client, superadmin, **params):
    r = client.get(f"{API}/superadmin/audit", headers=auth_header(superadmin), params={"entity_type": "password", **params})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture()
def biz(client, superadmin):
    """Direktorga parolni Super Admin bergan (odatdagi holat)."""
    b = create_business(client, superadmin)
    b["phone"] = b["owner"]["user"]["phone"]
    r = client.post(f"{API}/businesses/{b['id']}/members/{b['owner_member_id']}/password",
                    headers=auth_header(superadmin), json={"new_password": OLD})
    assert r.status_code == 204, r.text
    b["owner"] = login(client, b["phone"], OLD).json()
    return b


def admin_row(client, superadmin, bid):
    rows = client.get(f"{API}/superadmin/businesses", headers=auth_header(superadmin)).json()
    return next(b for b in rows if b["id"] == bid)


def test_owner_changes_password_and_superadmin_sees_it(client, superadmin, biz):
    before = admin_row(client, superadmin, biz["id"])
    assert before["owner_password_status"] == "issued" and before["owner_password_self_changed"] is False
    assert journal(client, superadmin, business_id=biz["id"]) == []
    assert change(client, biz["owner"], OLD, NEW).status_code == 204

    assert login(client, biz["phone"], OLD).status_code == 401 and login(client, biz["phone"], NEW).status_code == 200
    assert client.get(f"{API}/auth/me", headers=auth_header(biz["owner"])).status_code == 401      # eski sessiyalar yopildi

    after = admin_row(client, superadmin, biz["id"])
    assert after["owner_password_status"] == "own" and after["owner_password_self_changed"] is True
    assert after["owner_password_changed_at"] > before["owner_password_changed_at"]
    (row,) = journal(client, superadmin, business_id=biz["id"])
    assert row["action"] == "password_self" and row["user_phone"] == biz["phone"] and row["business_id"] == biz["id"]
    assert row["changes"] == {"device": "Chrome, macOS"} and row["created_at"]
    # Parolning o'zi hech qayerda yo'q
    everything = client.get(f"{API}/superadmin/audit", headers=auth_header(superadmin), params={"business_id": biz["id"]}).text
    assert NEW not in everything and OLD not in everything
    r = client.get(f"{API}/businesses/{biz['id']}/members/{biz['owner_member_id']}/password", headers=auth_header(superadmin))
    assert r.json()["password"] == NEW and r.json()["status"] == "own"                            # sql/097
    # Super Admin yangisini bersa, "o'zi o'zgartirgan" belgisi darhol yo'qoladi
    assert client.post(f"{API}/businesses/{biz['id']}/members/{biz['owner_member_id']}/password",
                       headers=auth_header(superadmin), json={"new_password": OLD}).status_code == 204
    again = admin_row(client, superadmin, biz["id"])
    assert again["owner_password_status"] == "issued" and again["owner_password_self_changed"] is False


def test_mistakes_are_explained_and_keep_the_session(client, superadmin, biz):
    def fails(old, new, status, code=None):
        r = change(client, biz["owner"], old, new)
        assert r.status_code == status, r.text
        if code:
            assert r.json()["detail"]["code"] == code and r.json()["detail"]["message"]
    fails("Xato12345", NEW, 403, "wrong_password")
    fails(None, NEW, 403, "wrong_password")
    fails(OLD, OLD, 422, "same_password")
    fails(OLD, "qisqa1", 422)
    fails(OLD, "faqatharflar", 422)
    assert client.get(f"{API}/auth/me", headers=auth_header(biz["owner"])).status_code == 200
    assert login(client, biz["phone"], OLD).status_code == 200
    assert journal(client, superadmin, business_id=biz["id"]) == []                                 # o'zgarmadi — yozuv yo'q


def test_guessing_current_password_is_limited(client, biz):
    for _ in range(get_settings().login_max_attempts):
        assert change(client, biz["owner"], "Xato12345", NEW).status_code == 403
    r = change(client, biz["owner"], OLD, NEW)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "account_locked"


def test_staff_password_stays_with_the_leader(client, superadmin, biz):
    for role in ("staff", "receptionist", "manager"):
        m = add_member(client, biz, role)
        r = change(client, m["tokens"], None, NEW)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "password_managed"
    assert journal(client, superadmin, business_id=biz["id"]) == []
    assert client.post(f"{API}/auth/password/forgot", json={"phone": biz["phone"]}).status_code == 403


def test_chain_gets_one_row_and_customer_none(client, superadmin, biz):
    branch = create_business(client, superadmin)
    from app.core.config import get_settings as gs
    from sqlalchemy import create_engine
    eng = create_engine(gs().migration_database_url)
    with eng.begin() as c:
        c.execute(text("UPDATE businesses SET parent_id = :h WHERE id = :b"), {"h": biz["id"], "b": branch["id"]})
        c.execute(text("UPDATE business_members SET user_id = :u WHERE id = :m"),
                  {"u": biz["owner"]["user"]["id"], "m": branch["owner_member_id"]})
    assert change(client, biz["owner"], OLD, NEW).status_code == 204
    assert len(journal(client, superadmin, user_id=biz["owner"]["user"]["id"])) == 1
    eng.dispose()

    customer = otp_login(client, new_phone())
    assert change(client, customer, None, NEW).status_code == 204
    assert journal(client, superadmin, user_id=customer["user"]["id"]) == []


def test_journal_functions_are_not_open_to_the_api_role(client, biz):
    uid = biz["owner"]["user"]["id"]
    with api_session(uid) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT app.note_password_change(:u, NULL, 'x')"), {"u": uid})
    with auth_session() as db, pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM audit_logs"))
