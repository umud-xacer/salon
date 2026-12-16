"""Super Admin muassasani butunlay o'chiradi: barcha bog'liq ma'lumot, fayllar; tasdiq nomi, huquqlar."""
import io
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import api_session
from tests.conftest import add_member, auth_header, create_business, otp_login
from tests.test_finance import book, ctx, pay, today, url  # noqa: F401  (ctx — fixture)


@pytest.fixture()
def biz(client, superadmin):
    return create_business(client, superadmin, modules=("booking", "finance", "inventory", "payroll"))


def png() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (60, 40), (10, 20, 30)).save(buf, "PNG")
    return buf.getvalue()


def delete(client, superadmin, biz_id, name):
    return client.request("DELETE", f"/api/v1/superadmin/businesses/{biz_id}", headers=auth_header(superadmin),
                          json={"confirm_name": name})


def name_of(client, superadmin, biz_id):
    rows = client.get("/api/v1/superadmin/businesses", headers=auth_header(superadmin)).json()
    return next(b["name"] for b in rows if b["id"] == biz_id)


def test_delete_with_all_data(client, superadmin, biz, ctx):
    owner = auth_header(biz["owner"])
    a = book(client, biz, ctx, "10:00", status="completed")
    p = pay(client, biz, ctx, a, a["total_price"]).json()["payments"][0]
    client.post(url(biz, f"payments/{p['id']}/refund"), headers=owner, json={"reason": "Sinov"})
    client.post(url(biz, "expenses"), headers=owner, json={"amount": 5000, "spent_at": today()})
    prod = client.post(url(biz, "products"), headers=owner,
                       json={"name": "Shampun", "unit": "dona", "cost_price": 1000, "sale_price": 2000, "min_qty": 1})
    assert prod.status_code == 201, prod.text
    mv = client.post(url(biz, f"products/{prod.json()['id']}/movements"), headers=owner,
                     json={"type": "purchase", "qty": 5, "unit_cost": 1000})
    assert mv.status_code == 201, mv.text
    photo = client.post(url(biz, "photos/upload"), headers=owner, files={"file": ("a.png", png(), "image/png")})
    assert photo.status_code == 201
    folder = Path(get_settings().media_dir).resolve() / "business" / str(biz["id"])
    assert folder.is_dir()
    customer = otp_login(client, "+998977770001")
    client.put(f"/api/v1/me/favorites/{biz['id']}", headers=auth_header(customer))

    name = name_of(client, superadmin, biz["id"])
    r = delete(client, superadmin, biz["id"], name)
    assert r.status_code == 204, r.text

    assert all(b["id"] != biz["id"] for b in
               client.get("/api/v1/superadmin/businesses", headers=auth_header(superadmin)).json())
    assert not folder.exists()
    assert client.get(f"/api/v1/catalog/businesses/{biz['slug']}").status_code == 404
    # Direktor faqat shu muassasada edi va hech qayerda mijoz emas — hisobi tozalandi (2026-12-16 egasi qarori)
    assert client.get("/api/v1/auth/me", headers=owner).status_code == 401
    with api_session(superadmin["user"]["id"]) as db:
        for table in ("appointments", "payments", "expenses", "products", "stock_movements", "business_members"):
            assert db.scalar(text(f"SELECT count(*) FROM {table} WHERE business_id = :b"), {"b": biz["id"]}) == 0
        log = db.execute(text("SELECT changes FROM audit_logs WHERE action = 'delete' AND entity_type = 'business' "
                              "AND entity_id = :b"), {"b": biz["id"]}).scalar()
        assert log["name"] == name                     # kim nimani o'chirgani Super Admin jurnalida qoladi


def test_wrong_confirm_name_keeps_business(client, superadmin, biz):
    r = delete(client, superadmin, biz["id"], "boshqa nom")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "confirm_mismatch"
    assert any(b["id"] == biz["id"] for b in client.get("/api/v1/superadmin/businesses",
                                                         headers=auth_header(superadmin)).json())


def test_only_superadmin_deletes(client, superadmin, biz):
    name = name_of(client, superadmin, biz["id"])
    manager = add_member(client, biz, "manager")
    for tokens in (biz["owner"], manager["tokens"]):
        r = client.request("DELETE", f"/api/v1/superadmin/businesses/{biz['id']}", headers=auth_header(tokens),
                           json={"confirm_name": name})
        assert r.status_code == 403
    assert delete(client, superadmin, 999999, "x").status_code == 404


def test_owner_cannot_delete_via_database(biz):
    """Baza darajasida ham: direktor o'z biznesini o'chira olmaydi."""
    with api_session(biz["owner"]["user"]["id"]) as db:
        with pytest.raises(DBAPIError):
            db.execute(text("DELETE FROM businesses WHERE id = :b"), {"b": biz["id"]})
        db.rollback()
        with pytest.raises(DBAPIError) as e:
            db.execute(text("SELECT app.delete_business(:b)"), {"b": biz["id"]})
        assert e.value.orig.sqlstate == "42501"


def _leftovers(bid: int) -> dict[str, int]:
    """business_id / head_id / parent_id ustuni bor har bir jadvalda shu muassasaga oid qatorlar soni."""
    from sqlalchemy import create_engine
    eng = create_engine(get_settings().migration_database_url)
    out = {}
    with eng.connect() as c:
        cols = c.execute(text("""
            SELECT col.table_name, col.column_name FROM information_schema.columns col
              JOIN information_schema.tables t ON t.table_name = col.table_name AND t.table_schema = col.table_schema
             WHERE col.table_schema = 'public' AND t.table_type = 'BASE TABLE'
               AND col.column_name IN ('business_id', 'head_id', 'parent_id')""")).all()
        for table, col in cols:
            if table == "businesses" and col == "parent_id":
                n = c.scalar(text("SELECT count(*) FROM businesses WHERE id = :b OR parent_id = :b"), {"b": bid})
            else:
                n = c.scalar(text(f'SELECT count(*) FROM "{table}" WHERE "{col}" = :b'), {"b": bid})
            if n:
                out[f"{table}.{col}"] = n
    eng.dispose()
    return out


def _hire(client, business, role, phone):
    r = client.post(f"/api/v1/businesses/{business['id']}/members", headers=auth_header(business["owner"]),
                    json={"phone": phone, "full_name": f"Xodim {role}", "role": role, "title": role})
    assert r.status_code == 201, r.text
    return otp_login(client, phone)["user"]["id"]


def test_no_leftovers_and_people_cleanup(client, superadmin, biz, ctx):
    """Hech bir jadvalda qoldiq qolmaydi; boshqa joyda ishlaydigan yoki mijoz bo'lgan odamning hisobi saqlanadi."""
    from sqlalchemy import create_engine
    from tests.conftest import new_phone
    a = book(client, biz, ctx, "11:00", status="completed")
    pay(client, biz, ctx, a, a["total_price"])
    other = create_business(client, superadmin)
    only_here = _hire(client, biz, "staff", new_phone())                    # faqat shu yerda — tozalanadi
    shared_phone = new_phone()
    shared = _hire(client, biz, "manager", shared_phone)                    # boshqa muassasada ham ishlaydi
    _hire(client, other, "staff", shared_phone)
    client_phone = new_phone()
    as_client = _hire(client, biz, "receptionist", client_phone)            # boshqa muassasada mijoz
    eng = create_engine(get_settings().migration_database_url)
    with eng.begin() as c:
        c.execute(text("INSERT INTO business_clients (business_id, user_id, full_name, phone) VALUES (:b, :u, 'Mijoz', :p)"),
                  {"b": other["id"], "u": as_client, "p": client_phone})
        # FK'siz jurnallar: ariza hodisasi va Super Admin boti xabari
        c.execute(text("INSERT INTO trial_events (business_id, business_name, owner_phone, event) "
                       "VALUES (:b, 'x', '+998900000000', 'signup')"), {"b": biz["id"]})
        c.execute(text("INSERT INTO superadmin_bot_admins (tg_user_id, chat_id, phone) "
                       "VALUES (777001, 777001, '+998900000001') ON CONFLICT DO NOTHING"))
        c.execute(text("INSERT INTO superadmin_bot_notices (kind, ref_id, business_id, tg_user_id, next_at) "
                       "VALUES ('signup', :b, :b, 777001, now())"), {"b": biz["id"]})
        c.execute(text("UPDATE users SET owner_password_enc = 'x' WHERE id = :u"), {"u": biz["owner"]["user"]["id"]})
    before = _leftovers(biz["id"])
    assert before.get("trial_events.business_id") and before.get("superadmin_bot_notices.business_id")

    assert delete(client, superadmin, biz["id"], name_of(client, superadmin, biz["id"])).status_code == 204
    assert _leftovers(biz["id"]) == {}
    with eng.connect() as c:
        def user(uid):
            return c.execute(text("SELECT status::text, full_name, password_hash, owner_password_enc, "
                                  "(SELECT count(*) FROM refresh_tokens r WHERE r.user_id = u.id) "
                                  "FROM users u WHERE id = :u"), {"u": uid}).one()
        for uid in (biz["owner"]["user"]["id"], only_here):
            assert tuple(user(uid)) == ("deleted", "", None, None, 0)
        for uid in (shared, as_client, other["owner"]["user"]["id"], superadmin["user"]["id"]):
            assert user(uid)[0] != "deleted"
        assert c.scalar(text("SELECT count(*) FROM audit_logs WHERE action = 'delete' AND entity_type = 'business' "
                             "AND entity_id = :b"), {"b": biz["id"]}) == 1
    eng.dispose()
    # Boshqa muassasa buzilmagan
    assert any(b["id"] == other["id"] for b in client.get("/api/v1/superadmin/businesses", headers=auth_header(superadmin)).json())
