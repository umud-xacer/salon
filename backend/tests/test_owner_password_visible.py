"""Direktor qo'ygan/almashtirgan parol Super Admin'ga ko'rinadi, boshqalarga — yo'q (sql/097, egasi qarori 2026-12-16)."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core import secretbox
from app.core.config import get_settings
from app.db.session import api_session, auth_session
from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login
from tests.test_business_signup import PW, signup
from tests.test_owner_password import NEW, OLD, biz, change, login  # noqa: F401
from tests.test_social_auth import bot  # noqa: F401

API = "/api/v1"


def reveal(client, tokens, bid, member_id):
    return client.get(f"{API}/businesses/{bid}/members/{member_id}/password", headers=auth_header(tokens))


def stored(user_id: int) -> str | None:
    with auth_session() as db:
        return db.scalar(text("SELECT owner_password_enc FROM users WHERE id = :u"), {"u": user_id})


def views(client, superadmin, bid) -> int:
    rows = client.get(f"{API}/superadmin/audit", headers=auth_header(superadmin), params={"business_id": bid}).json()
    return sum(1 for r in rows if r["action"] == "password_viewed")


def test_changed_password_visible_to_superadmin_and_audited(client, superadmin, biz):
    assert change(client, biz["owner"], OLD, NEW).status_code == 204
    enc = stored(biz["owner"]["user"]["id"])
    assert enc and NEW not in enc                                                    # shifrlangan, ochiq matn yo'q
    before = views(client, superadmin, biz["id"])
    r = reveal(client, superadmin, biz["id"], biz["owner_member_id"])
    assert r.status_code == 200 and r.json() == r.json() | {"password": NEW, "status": "own"}
    assert views(client, superadmin, biz["id"]) == before + 1
    # Yana almashtirsa — yangisi ko'rinadi
    owner = login(client, biz["phone"], NEW).json()
    assert change(client, owner, NEW, "Uchinchi2026x").status_code == 204
    assert reveal(client, superadmin, biz["id"], biz["owner_member_id"]).json()["password"] == "Uchinchi2026x"


def test_superadmin_issuing_new_password_drops_the_old_copy(client, superadmin, biz):
    assert change(client, biz["owner"], OLD, NEW).status_code == 204
    uid = biz["owner"]["user"]["id"]
    assert stored(uid)
    assert client.post(f"{API}/businesses/{biz['id']}/members/{biz['owner_member_id']}/password",
                       headers=auth_header(superadmin), json={"new_password": "Berilgan2026q"}).status_code == 204
    assert stored(uid) is None
    r = reveal(client, superadmin, biz["id"], biz["owner_member_id"]).json()
    assert r["password"] == "Berilgan2026q" and r["status"] == "issued"


def test_trial_signup_password_visible(client, bot, superadmin):
    phone = new_phone()
    s = signup(client, phone)
    eng = create_engine(get_settings().migration_database_url)
    with eng.begin() as c:
        mid = c.scalar(text("SELECT id FROM business_members WHERE business_id = :b AND role = 'owner'"),
                       {"b": s["business_id"]})
    eng.dispose()
    r = reveal(client, superadmin, s["business_id"], mid)
    assert r.status_code == 200 and r.json()["password"] == PW and r.json()["status"] == "own"


def test_nobody_else_sees_it(client, superadmin, biz):
    manager = add_member(client, biz, "manager")                                  # sessiyalar yopilishidan oldin
    assert change(client, biz["owner"], OLD, NEW).status_code == 204
    uid, bid, mid = biz["owner"]["user"]["id"], biz["id"], biz["owner_member_id"]
    owner = login(client, biz["phone"], NEW).json()
    other = create_business(client, superadmin)
    for tokens in (owner, manager["tokens"], other["owner"]):
        r = reveal(client, tokens, bid, mid)
        assert r.status_code in (403, 404) or r.json()["password"] is None, r.text
    # API roli ustunni to'g'ridan-to'g'ri o'qiy olmaydi, funksiya esa faqat Super Admin uchun
    with api_session(uid) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT owner_password_enc FROM users WHERE id = :u"), {"u": uid})
    with api_session(uid) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT * FROM app.owner_password(:b, :m)"), {"b": bid, "m": mid})


def test_customer_staff_and_superadmin_passwords_not_kept(client, superadmin, biz):
    customer = otp_login(client, new_phone())
    assert change(client, customer, None, NEW).status_code == 204
    assert stored(customer["user"]["id"]) is None
    staff = add_member(client, biz, "staff")
    assert stored(staff["tokens"]["user"]["id"]) is None
    assert stored(superadmin["user"]["id"]) is None


def test_superadmin_only_for_owner_members(client, superadmin, biz):
    staff = add_member(client, biz, "staff")
    with api_session(superadmin["user"]["id"]) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT * FROM app.owner_password(:b, :m)"), {"b": biz["id"], "m": staff["member"]["id"]})


def test_sealed_owner_value_bound_to_user():
    token = secretbox.seal_owner("Parol2026x", 7)
    assert secretbox.open_owner(token, 7) == "Parol2026x"
    assert secretbox.open_owner(token, 8) is None
    assert secretbox.open_sealed(token, 7) is None                                # xodim kaliti bilan ochilmaydi


def test_signups_list_shows_everything_entered(client, bot, superadmin):
    """Arizalar: ro'yxatdan o'tishda kiritilgan hamma narsa (parol va xaritadagi joy ham) Super Admin'ga ko'rinadi."""
    phone = new_phone()
    s = signup(client, phone, lat=38.8612, lng=65.7893)
    rows = client.get(f"{API}/superadmin/signups", headers=auth_header(superadmin), params={"status": "all"}).json()
    row = next(r for r in rows if r["business_id"] == s["business_id"])
    assert row | {"owner_name": "Dilnoza Karimova", "owner_phone": phone, "team_size": "2-5", "city": "Qarshi",
                  "region": "Qashqadaryo viloyati", "address": "Mustaqillik ko'chasi, 5",
                  "contact_phone": "+998901112233", "owner_password_status": "own"} == row
    assert abs(row["lat"] - 38.8612) < 1e-4 and abs(row["lng"] - 65.7893) < 1e-4 and row["location_pending"]
    r = reveal(client, superadmin, s["business_id"], row["owner_member_id"])
    assert r.status_code == 200 and r.json()["password"] == PW
    # Direktorning o'zi bu ro'yxatni ko'ra olmaydi
    assert client.get(f"{API}/superadmin/signups", headers=auth_header(s)).status_code == 403
