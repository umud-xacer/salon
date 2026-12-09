"""Bo'limlar ko'rinishi va server huquqlari bir-biriga zid bo'lmasin (veb registry.tsx va mobil staffBusiness.ts
shu qoidalarga tayanadi): menyuda ko'rinsa — ochiladi, ko'rinmasa — server ham yopiq."""
from tests.conftest import add_member, auth_header, create_business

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
