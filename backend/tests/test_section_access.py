"""Bo'limlar ko'rinishi va server huquqlari bir-biriga zid bo'lmasin (veb registry.tsx va mobil staffBusiness.ts
shu qoidalarga tayanadi): menyuda ko'rinsa — ochiladi, ko'rinmasa — server ham yopiq."""
import os
from pathlib import Path

from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login

API = "/api/v1"


def me_perms(client, tokens, biz_id):
    me = client.get(f"{API}/auth/me", headers=auth_header(tokens)).json()
    m = next(x for x in me["memberships"] if x["business_id"] == biz_id)
    return m, set(m["permissions"]), set(m["modules"])


def test_role_defaults_match_menu_rules(client, superadmin):
    biz = create_business(client, superadmin, modules=("booking", "inventory", "payroll"))
    b = biz["id"]
    staff = add_member(client, biz, "staff")
    rec = add_member(client, biz, "receptionist")

    # Xodim: standart bo'yicha Ombor/Narxlar yo'q (veb alsoStaff faqat shaxsiy huquqda ochadi)
    m, perms, mods = me_perms(client, staff["tokens"], b)
    assert m["panel"] == "staff" and {"inventory", "payroll"} <= mods
    assert not perms & {"inventory.view", "inventory.manage", "appointments.view_all", "payroll.manage"}
    h = auth_header(staff["tokens"])
    assert client.get(f"{API}/businesses/{b}/products", headers=h).status_code == 403
    assert client.get(f"{API}/businesses/{b}/price-grid", headers=h).status_code == 403
    assert client.get(f"{API}/businesses/{b}/staff-stock?mine=true", headers=h).status_code == 200    # Tovarlarim
    assert client.get(f"{API}/businesses/{b}/my-payroll", headers=h).status_code == 200               # Oylik

    # Qabulxona: admin paneli; Ombor yo'q -> "Tovarlarim" va "Oyliklarim" admin panelida ko'rinadi va ochiladi
    m, perms, _ = me_perms(client, rec["tokens"], b)
    assert m["panel"] == "admin" and "appointments.view_all" in perms
    assert not perms & {"inventory.view", "inventory.manage", "payroll.manage"}
    h = auth_header(rec["tokens"])
    assert client.get(f"{API}/businesses/{b}/price-grid", headers=h).status_code == 200
    assert client.get(f"{API}/businesses/{b}/staff-stock?mine=true", headers=h).status_code == 200
    assert client.get(f"{API}/businesses/{b}/my-payroll", headers=h).status_code == 200


def test_personal_grant_opens_section_for_staff(client, superadmin):
    """Xodimga Ombor ko'rish huquqi shaxsan berilsa — /auth/me da ko'rinadi (veb xodim panelida ham Ombor ochiladi)."""
    biz = create_business(client, superadmin, modules=("booking", "inventory"))
    b = biz["id"]
    staff = add_member(client, biz, "staff")
    r = client.put(f"{API}/businesses/{b}/members/{staff['member']['id']}/permissions/inventory.view",
                   headers=auth_header(biz["owner"]), json={"granted": True})
    assert r.status_code == 204, r.text
    _, perms, _ = me_perms(client, staff["tokens"], b)
    assert "inventory.view" in perms and "inventory.manage" not in perms        # Ombor + "Tovarlarim" bo'limi
    assert client.get(f"{API}/businesses/{b}/products", headers=auth_header(staff["tokens"])).status_code == 200


def test_module_off_hides_and_closes(client, superadmin):
    """Modul o'chiq — /auth/me da modul ham, unga bog'liq huquq ham yo'q; server yopiq."""
    biz = create_business(client, superadmin, modules=("booking",))
    b = biz["id"]
    staff = add_member(client, biz, "staff")
    _, perms, mods = me_perms(client, biz["owner"], b)
    assert "inventory" not in mods and "payroll" not in mods
    assert "inventory.view" not in perms and "payroll.manage" not in perms
    assert client.get(f"{API}/businesses/{b}/staff-stock?mine=true", headers=auth_header(staff["tokens"])).status_code == 403


BASE = {"booking", "finance", "inventory", "payroll", "reviews"}
BASE_SQL = Path(__file__).resolve().parents[1] / "sql" / "081_base_modules.sql"


def test_new_business_full_menu_same_for_all_kinds(client, superadmin):
    """Modul tanlanmasa ham har qanday yo'nalishdagi direktor sartaroshxona bilan bir xil bo'lim va huquqlarni oladi."""
    cats = client.get(f"{API}/superadmin/business-types", headers=auth_header(superadmin)).json()
    slugs = {c["slug"] for c in cats}
    assert {"face_care", "barbershop"} & slugs == {"face_care", "barbershop"}, slugs
    seen = {}
    for c in cats:
        phone = new_phone()
        r = client.post(f"{API}/superadmin/businesses", headers=auth_header(superadmin), json={
            "name": f"Menyu {c['slug']}", "slug": f"menyu-{phone[-7:]}", "category_id": c["id"], "city": "Toshkent",
            "lat": 41.3, "lng": 69.24, "owner_phone": phone, "owner_full_name": "Direktor"})
        assert r.status_code == 201, r.text
        m, perms, mods = me_perms(client, otp_login(client, phone), r.json()["id"])
        assert m["role"] == "owner" and m["panel"] == "admin"
        seen[c["slug"]] = (frozenset(perms), frozenset(mods))
    assert len(set(seen.values())) == 1, seen
    perms, mods = seen["face_care"]
    assert BASE <= mods
    assert {"finance.view", "inventory.view", "payroll.manage", "clients.view", "appointments.view_all"} <= perms


def test_base_modules_migration(client, superadmin):
    """sql/081: faqat booking bilan ochilganiga asosiy modullar qo'shiladi; ataylab o'chirilgani va pullik modul tegilmaydi."""
    from sqlalchemy import create_engine
    only_booking = create_business(client, superadmin)
    turned_off = create_business(client, superadmin)
    r = client.put(f"{API}/superadmin/businesses/{turned_off['id']}/modules/inventory",
                   headers=auth_header(superadmin), json={"enabled": False})
    assert r.status_code == 204, r.text
    _, perms, mods = me_perms(client, only_booking["owner"], only_booking["id"])
    assert "finance" not in mods and "finance.view" not in perms          # muammoning o'zi

    sql = BASE_SQL.read_text(encoding="utf-8")
    engine = create_engine(os.environ["MIGRATION_DATABASE_URL"])
    mods_sql = ("SELECT array_agg(code::text) FROM modules WHERE app.module_enabled(%s, code)")
    try:
        with engine.connect() as c:                                       # ROLLBACK: boshqa testlar bazasi o'zgarmasin
            c.exec_driver_sql("UPDATE module_prices SET monthly_fee = 50000 WHERE module_code = 'payroll'")
            c.connection.driver_connection.execute(sql)
            got = lambda b: set(c.exec_driver_sql(mods_sql, (b["id"],)).scalar())
            assert got(only_booking) & BASE == BASE - {"payroll"}
            assert got(turned_off) & BASE == BASE - {"payroll", "inventory"}
            count = "SELECT count(*) FROM audit_logs WHERE changes ->> 'by' = 'migration_081' AND business_id = %s"
            assert c.exec_driver_sql(count, (only_booking["id"],)).scalar() == 1
            c.connection.driver_connection.execute(sql)                   # takror — hech narsa qo'shilmaydi
            assert c.exec_driver_sql(count, (only_booking["id"],)).scalar() == 1
            c.rollback()
    finally:
        engine.dispose()
