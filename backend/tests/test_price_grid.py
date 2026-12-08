"""Narxlar setkasi: qabulxona/administrator/direktor ustalar narxini ko'radi (faqat o'qish), usta va begona — yo'q."""
from tests.conftest import add_member, auth_header, create_business, new_phone, otp_login
from tests.test_schedule import new_master, new_service


def test_price_grid_for_admin_roles_not_for_masters(client, superadmin, database):
    cats = {}
    for c in client.get("/api/v1/catalog/categories").json():
        cats[c["slug"]] = c["id"]
    # "Yuz chistkasi va parvarishi" yo'nalishida ham ishlashi shart
    biz = create_business(client, superadmin, category_id=cats["face_care"])
    s1 = new_service(client, biz, duration=60)
    s2 = new_service(client, biz, duration=30)
    master = new_master(client, biz, s1)
    mid = master["member"]["id"]
    owner = auth_header(biz["owner"])
    # Ustaga xos narx: s1 — 80 000, s2 — umumiy narx
    r = client.put(f"/api/v1/businesses/{biz['id']}/members/{mid}/services", headers=owner, json={"services": [
        {"service_id": s1["id"], "custom_price": 80000}, {"service_id": s2["id"]}]})
    assert r.status_code == 200, r.text
    url = f"/api/v1/businesses/{biz['id']}/price-grid"

    for role in ("receptionist", "manager"):
        h = auth_header(add_member(client, biz, role)["tokens"])
        r = client.get(url, headers=h)
        assert r.status_code == 200, (role, r.text)
        g = r.json()
        assert {x["id"] for x in g["services"]} >= {s1["id"], s2["id"]}
        assert mid in {x["id"] for x in g["staff"]}
        cells = {(c["member_id"], c["service_id"]): c for c in g["cells"]}
        assert cells[(mid, s1["id"])]["price"] == 80000 and cells[(mid, s1["id"])]["custom_price"] is True
        assert cells[(mid, s2["id"])]["price"] == 50000 and cells[(mid, s2["id"])]["custom_price"] is False
    assert client.get(url, headers=owner).status_code == 200

    # Usta (o'z narxlari "Xizmatlarim"da), oddiy mijoz va boshqa muassasa direktori — ruxsat yo'q
    assert client.get(url, headers=auth_header(master["tokens"])).status_code == 403
    assert client.get(url, headers=auth_header(otp_login(client, new_phone()))).status_code == 403
    other = create_business(client, superadmin)
    assert client.get(url, headers=auth_header(other["owner"])).status_code == 403
