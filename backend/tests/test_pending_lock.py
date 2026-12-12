"""Super Admin tasdiqlamaguncha muassasa server tomonda ham yopiq (sql/083_pending_lock_login_notice.sql).

Avval faqat veb-oyna to'xtatardi: API orqali xizmat/xodim qo'shsa, hatto darrov ishlaydigan filial ochsa bo'lardi.
"""
import pytest
from sqlalchemy import text

from app.db.session import api_session
from tests.conftest import auth_header, create_business, new_phone
from tests.test_business_signup import API, bot, owner_db, signup  # noqa: F401

BASE = {"booking", "finance", "inventory", "payroll", "reviews"}
SERVICE = {"name": "Soch olish", "price": 50000, "duration_min": 30}
BRANCH = {"branch_name": "Ikkinchi", "region": "Qashqadaryo viloyati", "city": "Qarshi", "address": "Markaz",
          "lat": 38.86, "lng": 65.79}


def membership(client, tokens) -> dict:
    return client.get(f"{API}/auth/me", headers=auth_header(tokens)).json()["memberships"][0]


@pytest.mark.parametrize("category_id", [1, 2, 3, 4, 5])
def test_pending_is_locked_until_approved(client, bot, superadmin, owner_db, category_id):
    s = signup(client, new_phone(), category_id=category_id)
    h, b, sa = auth_header(s), s["business_id"], auth_header(superadmin)
    m = membership(client, s)
    assert m["business_status"] == "pending" and m["operational"] is False and m["permissions"] == []

    assert client.post(f"{API}/businesses/{b}/services", headers=h, json=SERVICE).status_code == 403
    r = client.post(f"{API}/businesses/{b}/members", headers=h, json={
        "phone": new_phone(), "full_name": "Xodim", "role": "staff", "title": "Usta"})
    assert r.status_code == 403
    assert client.patch(f"{API}/businesses/{b}/profile", headers=h, json={"description": "x"}).status_code in (403, 404)
    # Bazaning o'zi ham qaytaradi (API'ni chetlab o'tganda)
    with api_session(s["user"]["id"]) as db:
        assert db.scalar(text("SELECT count(*) FROM permissions WHERE app.has_perm(:b, code)"), {"b": b}) == 0
    with owner_db.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM services WHERE business_id = :b"), {"b": b}) == 0
    # Ariza holati va kirish ochiq qoladi
    assert client.get(f"{API}/businesses/{b}/onboarding", headers=h).json()["status"] == "pending"

    assert client.post(f"{API}/superadmin/signups/{b}/approve", headers=sa, json={}).status_code == 204
    m = membership(client, s)                                       # qayta kirish shart emas
    assert m["business_status"] == "active" and m["operational"] is True
    assert set(m["modules"]) == BASE and "business.manage" in m["permissions"]
    assert client.post(f"{API}/businesses/{b}/services", headers=h, json=SERVICE).status_code == 201


def test_pending_owner_cannot_open_active_branch_or_pay(client, bot, superadmin, owner_db):
    s = signup(client, new_phone())
    b = s["business_id"]
    with api_session(s["user"]["id"]) as db:
        with pytest.raises(Exception, match="permission_denied"):
            db.execute(text("SELECT app.create_branch(:b, 'Ikkinchi', NULL, 'Qarshi', 'Markaz', 38.86, 65.79)"), {"b": b})
        db.rollback()
        assert db.scalar(text("SELECT app.billing_owner(:b)"), {"b": b}) is False
    with owner_db.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM businesses WHERE parent_id = :b"), {"b": b}) == 0


def test_every_member_write_route_refuses_pending(client, bot, superadmin):
    """Muassasa ichidagi hamma yozish yo'llari: kutilayotgan direktorga birortasi ham 2xx qaytarmaydi."""
    s = signup(client, new_phone())
    h, b = auth_header(s), s["business_id"]
    paths = client.get("/openapi.json").json()["paths"] if client.get("/openapi.json").status_code == 200 \
        else client.app.openapi()["paths"]
    opened, checked = [], 0
    for path, methods in paths.items():
        if "/businesses/{business_id}" not in path or "/superadmin/" in path:
            continue
        url = path.replace("{business_id}", str(b))
        for name in ("{member_id}",):
            url = url.replace(name, str(s.get("member_id") or membership(client, s)["member_id"]))
        if "{" in url:
            continue
        for method in {"post", "put", "patch", "delete"} & set(methods):
            checked += 1
            r = client.request(method.upper(), url, headers=h, json={})
            if r.status_code < 300:
                opened.append((method, path, r.text[:80]))
    assert checked > 20 and opened == []


def test_signup_is_approved_only_through_applications(client, bot, superadmin):
    s = signup(client, new_phone())
    b, sa = s["business_id"], auth_header(superadmin)
    r = client.patch(f"{API}/superadmin/businesses/{b}/status", headers=sa, json={"status": "active"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "signup_pending"
    assert membership(client, s)["business_status"] == "pending"


def test_admin_created_business_works_at_once(client, superadmin):
    """Super Admin o'zi ochgan muassasa — avvalgidek darrov ishlaydi."""
    biz = create_business(client, superadmin)
    m = membership(client, biz["owner"])
    assert m["business_status"] == "active" and m["operational"] is True and "business.manage" in m["permissions"]
