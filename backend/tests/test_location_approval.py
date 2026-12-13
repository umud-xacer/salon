"""sql/089: direktor qo'ygan lokatsiya Super Admin tasdiqlamaguncha ilovada (ochiq ma'lumotda) ko'rinmaydi."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app import worker
from app.core.config import get_settings
from app.db.session import api_session
from tests.conftest import add_member, auth_header, create_business, new_phone
from tests.test_business_signup import PW, _age, _approve, owner_db, verify_phone  # noqa: F401
from tests.test_social_auth import bot  # noqa: F401

API = "/api/v1"
QARSHI = {"region": "Qashqadaryo viloyati", "city": "Qarshi shahri", "address": "Nasaf ko'chasi 5", "lat": 38.8606, "lng": 65.7891}


def profile(client, biz, body=None):
    url, h = f"{API}/businesses/{biz['id']}/profile", auth_header(biz["owner"])
    r = client.patch(url, headers=h, json=body) if body is not None else client.get(url, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def review(client, superadmin, request_id, action="approve", **body):
    return client.post(f"{API}/superadmin/location-requests/{request_id}/{action}", headers=auth_header(superadmin), json=body)


def public(client, slug):
    return client.get(f"{API}/catalog/businesses/{slug}")


def queue(client, superadmin):
    return {b["id"]: b for b in client.get(f"{API}/superadmin/location-requests", headers=auth_header(superadmin)).json()}


@pytest.fixture()
def biz(client, superadmin):
    b = create_business(client, superadmin)
    r = client.post(f"{API}/businesses/{b['id']}/services", headers=auth_header(b["owner"]),
                    json={"name": "Soch olish", "duration_min": 30, "price": 50000})
    assert r.status_code == 201, r.text
    return b


def test_change_is_hidden_until_approved(client, superadmin, biz):
    before = public(client, biz["slug"]).json()
    p = profile(client, biz, QARSHI)
    assert p["lat"] == before["lat"] and p["address"] == before["address"]           # tasdiqlangani o'zgarmadi
    q = p["location_request"]
    assert q["status"] == "pending" and q["lat"] == QARSHI["lat"] and q["address"] == QARSHI["address"] and q["moved_m"] > 1000
    now = public(client, biz["slug"])
    assert "Nasaf" not in now.text and (now.json()["lat"], now.json()["city"]) == (before["lat"], before["city"])
    near = client.get(f"{API}/catalog/businesses/nearby", params={"lat": QARSHI["lat"], "lng": QARSHI["lng"], "radius_m": 3000})
    assert near.status_code == 200 and biz["slug"] not in near.text

    assert queue(client, superadmin)[biz["id"]]["location_request"]["id"] == q["id"]
    n = client.get(f"{API}/superadmin/signups/count", headers=auth_header(superadmin)).json()["locations"]
    assert n >= 1
    assert review(client, superadmin, q["id"]).status_code == 204
    after = public(client, biz["slug"]).json()
    assert (after["lat"], after["lng"], after["address"]) == (QARSHI["lat"], QARSHI["lng"], QARSHI["address"])
    near = client.get(f"{API}/catalog/businesses/nearby", params={"lat": QARSHI["lat"], "lng": QARSHI["lng"], "radius_m": 3000})
    assert biz["slug"] in near.text
    p = profile(client, biz)
    assert p["location_request"] is None and p["region"] == QARSHI["region"]
    assert biz["id"] not in queue(client, superadmin)


def test_first_location_appears_after_approval(client, superadmin, biz):
    client.patch(f"{API}/superadmin/businesses/{biz['id']}", headers=auth_header(superadmin), json={"lat": None, "lng": None})
    assert public(client, biz["slug"]).status_code == 404
    q = profile(client, biz, QARSHI)["location_request"]
    assert q["moved_m"] is None and public(client, biz["slug"]).status_code == 404
    assert review(client, superadmin, q["id"]).status_code == 204
    assert public(client, biz["slug"]).status_code == 200


def test_reject_resubmit_and_stale_approval(client, superadmin, biz):
    first = profile(client, biz, QARSHI)["location_request"]
    second = profile(client, biz, {"lat": 38.87, "lng": 65.80})["location_request"]
    assert second["id"] != first["id"] and second["address"] == QARSHI["address"]     # qolgani saqlandi
    r = review(client, superadmin, first["id"])                                       # eski ko'rinishni tasdiqlab bo'lmaydi
    assert r.status_code == 409 and r.json()["detail"]["code"] == "location_request_changed"
    assert review(client, superadmin, second["id"], "reject", reason="Nuqta ko'chada emas").status_code == 204
    q = profile(client, biz)["location_request"]
    assert q["status"] == "rejected" and q["reject_reason"] == "Nuqta ko'chada emas"
    assert review(client, superadmin, second["id"]).status_code == 409
    assert public(client, biz["slug"]).json()["lat"] != 38.87
    assert profile(client, biz, QARSHI)["location_request"]["status"] == "pending"


def test_returning_to_approved_place_closes_request(client, superadmin, biz):
    p = profile(client, biz)
    same = {k: p[k] for k in ("region", "city", "address", "lat", "lng")}
    assert profile(client, biz, same)["location_request"] is None                     # o'zgarish yo'q — so'rov yo'q
    assert profile(client, biz, QARSHI)["location_request"]
    assert profile(client, biz, same)["location_request"] is None
    # Boshqa maydonlar tasdiqsiz darhol saqlanadi
    assert profile(client, biz, {"description": "Yangi matn"})["location_request"] is None
    assert public(client, biz["slug"]).json()["description"] == "Yangi matn"


def test_superadmin_edit_wins_and_other_edit_keeps_request(client, superadmin, biz):
    profile(client, biz, QARSHI)
    url, h = f"{API}/superadmin/businesses/{biz['id']}", auth_header(superadmin)
    r = client.patch(url, headers=h, json={"name": "Yangi Nom"})
    assert r.status_code == 200 and r.json()["location_request"]["status"] == "pending"
    r = client.patch(url, headers=h, json={"lat": 41.3, "lng": 69.25})
    assert r.status_code == 200 and r.json()["location_request"] is None and r.json()["lat"] == 41.3


def test_permissions_and_database_guard(client, superadmin, biz):
    q = profile(client, biz, QARSHI)["location_request"]
    other = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")
    for who in (biz["owner"], other["owner"], staff["tokens"]):
        h = auth_header(who)
        assert client.get(f"{API}/superadmin/location-requests", headers=h).status_code == 403
        assert client.post(f"{API}/superadmin/location-requests/{q['id']}/approve", headers=h).status_code == 403
    assert client.patch(f"{API}/businesses/{biz['id']}/profile", headers=auth_header(staff["tokens"]), json=QARSHI).status_code == 403

    def uid(tokens):
        return client.get(f"{API}/auth/me", headers=auth_header(tokens)).json()["user"]["id"]
    owner = uid(biz["owner"])
    for who in (uid(other["owner"]), uid(staff["tokens"])):                            # RLS: begona va oddiy xodim ko'rmaydi
        with api_session(who) as db:
            assert db.scalar(text("SELECT count(*) FROM business_location_requests WHERE business_id = :b"), {"b": biz["id"]}) == 0
            with pytest.raises(DBAPIError):
                db.execute(text("SELECT app.location_submit(:b, '{}')"), {"b": biz["id"]})
    for sql in ("UPDATE businesses SET location = NULL WHERE id = :b", "UPDATE businesses SET address = 'x' WHERE id = :b",
                "UPDATE business_location_requests SET status = 'rejected' WHERE business_id = :b",
                "DELETE FROM business_location_requests WHERE business_id = :b", "SELECT app.trial_extend(:b)"):
        with api_session(owner) as db, pytest.raises(DBAPIError):                      # API chetlab o'tilsa ham
            db.execute(text(sql), {"b": biz["id"]})
    with api_session(owner) as db, pytest.raises(DBAPIError):
        db.execute(text("SELECT app.location_review(:q, TRUE, NULL)"), {"q": q["id"]})


def _signup(client, **place):
    phone = new_phone()
    v = verify_phone(client, phone)
    r = client.post(f"{API}/onboarding/signup", json={
        "signup_token": v["signup_token"], "full_name": "Dilnoza Karimova", "password": PW, "category_id": 1,
        "team_size": "2-5", "business_name": "Xaritali Salon", **place})
    return r, v


def _fill(client, bid, h):
    svc = client.post(f"{API}/businesses/{bid}/services", headers=h, json={"name": "Kesish", "duration_min": 30, "price": 80000}).json()
    m = client.post(f"{API}/businesses/{bid}/members", headers=h,
                    json={"phone": new_phone(), "full_name": "Usta Ali", "role": "staff"}).json()
    client.put(f"{API}/businesses/{bid}/members/{m['id']}/services", headers=h, json={"services": [{"service_id": svc["id"]}]})


def test_signup_map_point_waits_for_approval(client, superadmin, bot):
    r, _ = _signup(client, **(QARSHI | {"lat": 51.5, "lng": 0.1}))
    assert r.status_code == 422
    r, _ = _signup(client, **QARSHI)
    assert r.status_code == 201, r.text
    s, h = r.json(), auth_header(r.json())
    bid = s["business_id"]
    b = queue(client, superadmin)[bid]
    assert b["lat"] is None and b["address"] == QARSHI["address"] and b["location_request"]["lat"] == QARSHI["lat"]
    _approve(client, superadmin, bid)                                                  # ariza tasdig'i — hali lokatsiya emas
    _fill(client, bid, h)
    o = client.get(f"{API}/businesses/{bid}/onboarding", headers=h).json()["readiness"]
    assert o["location"] and o["location_pending"] and o["all_filled"] and not o["visible"]
    assert public(client, s["business_slug"]).status_code == 404
    assert review(client, superadmin, b["location_request"]["id"]).status_code == 204
    o = client.get(f"{API}/businesses/{bid}/onboarding", headers=h).json()["readiness"]
    assert o["visible"] and not o["location_pending"]
    assert public(client, s["business_slug"]).json()["lat"] == QARSHI["lat"]


def test_trial_is_extended_while_location_waits(client, superadmin, bot, owner_db, monkeypatch):
    """Super Admin kechiksa, hammasini bajargan direktorning muassasasi o'chib ketmaydi."""
    monkeypatch.setattr(get_settings(), "trial_dry_run", False)
    r, _ = _signup(client, **QARSHI)
    s, h = r.json(), auth_header(r.json())
    bid = s["business_id"]
    _approve(client, superadmin, bid)
    _fill(client, bid, h)
    _age(owner_db, bid, 5.1, ended=True)
    worker.trial_watch()
    o = client.get(f"{API}/businesses/{bid}/onboarding", headers=h).json()
    assert o["status"] == "trial" and o["days_left"] == 2
    m = client.get(f"{API}/auth/me", headers=h).json()["memberships"][0]
    assert m["operational"] is True                                                    # panel ochiq
    q = queue(client, superadmin)[bid]["location_request"]
    _age(owner_db, bid, 5.1, ended=True)
    assert review(client, superadmin, q["id"], "reject", reason="Aniq emas").status_code == 204
    worker.trial_watch()                                                               # rad etilgach ham to'g'rilashga 2 kun
    assert client.get(f"{API}/businesses/{bid}/onboarding", headers=h).json()["status"] == "trial"
    q = client.patch(f"{API}/businesses/{bid}/profile", headers=h, json=QARSHI | {"address": "Nasaf 7"}).json()["location_request"]
    assert review(client, superadmin, q["id"]).status_code == 204
    _age(owner_db, bid, 5.1, ended=True)
    worker.trial_watch()
    assert client.get(f"{API}/businesses/{bid}/onboarding", headers=h).json()["status"] == "converted"


def test_street_is_looked_up_when_house_has_none(monkeypatch):
    from app.services import nominatim
    nominatim._cache.clear()
    house = {"display_name": "18, 6 daxa, Sergeli", "address": {"house_number": "18", "suburb": "Sergeli", "ISO3166-2-lvl4": "UZ-TK"}}
    asked = []

    def fake(lat, lng, zoom=18):
        asked.append(zoom)
        return house if zoom == 18 else {"address": {"road": "Chinor ko'chasi"}}
    monkeypatch.setattr(nominatim, "_fetch", fake)
    assert nominatim.reverse(41.2021, 69.2230).address == "Chinor ko'chasi" and asked == [18, 17]

    def down(lat, lng, zoom=18):
        if zoom == 17:
            raise nominatim.AddressUnavailable("x")
        return house
    monkeypatch.setattr(nominatim, "_fetch", down)
    assert nominatim.reverse(41.3021, 69.2230).address == "Sergeli"                    # asosiy javob yo'qolmaydi
    nominatim._cache.clear()
