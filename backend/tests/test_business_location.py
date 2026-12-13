"""sql/076: muassasa nuqtasi faqat O'zbekiston hududida — masofa va "Yo'nalish" shu nuqtadan hisoblanadi.
(0,0), lat/lng almashgan yoki boshqa davlatdagi nuqta API'da ham, bazada ham rad etiladi."""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from tests.conftest import approve_location, auth_header, create_business

API = "/api/v1"


@pytest.mark.parametrize("lat,lng", [(0, 0), (69.2401, 41.2995), (51.5, 0.1), (41.3, 80)])
def test_create_rejects_points_outside_uzbekistan(client, superadmin, lat, lng):
    r = client.post(f"{API}/superadmin/businesses", headers=auth_header(superadmin), json={
        "name": "Joysiz salon", "slug": f"joysiz-{abs(int(lat * 1000))}-{abs(int(lng * 1000))}", "category_id": 1,
        "city": "Toshkent", "lat": lat, "lng": lng, "owner_phone": "+998901112233", "owner_full_name": "Ega",
    })
    assert r.status_code == 422, r.text


def test_owner_profile_location(client, superadmin):
    biz = create_business(client, superadmin)
    url = f"{API}/businesses/{biz['id']}/profile"
    h = auth_header(biz["owner"])
    assert client.patch(url, headers=h, json={"lat": 69.2401, "lng": 41.2995}).status_code == 422   # almashgan
    assert client.patch(url, headers=h, json={"lat": 0, "lng": 0}).status_code == 422
    r = client.patch(url, headers=h, json={"lat": 38.8606, "lng": 65.7891})                         # Qarshi
    assert r.status_code == 200, r.text
    approve_location(client, superadmin, biz["id"])
    eng = create_engine(get_settings().migration_database_url)
    try:
        with eng.connect() as c:
            lat, lng = c.execute(text("SELECT ST_Y(location::geometry), ST_X(location::geometry) FROM businesses WHERE id = :id"),
                                 {"id": biz["id"]}).one()
    finally:
        eng.dispose()
    assert (round(lat, 4), round(lng, 4)) == (38.8606, 65.7891)


def test_database_check_blocks_any_path(client, superadmin):
    """API chetlab o'tilsa ham (superuser SQL) — CHECK rad etadi."""
    biz = create_business(client, superadmin)
    eng = create_engine(get_settings().migration_database_url)
    try:
        with eng.connect() as c:
            for lng, lat in ((0, 0), (41.2995, 69.2401)):
                with pytest.raises(IntegrityError):
                    c.execute(text("UPDATE businesses SET location = ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography "
                                   "WHERE id = :id"), {"lng": lng, "lat": lat, "id": biz["id"]})
                c.rollback()
            c.execute(text("UPDATE businesses SET location = NULL WHERE id = :id"), {"id": biz["id"]})   # bo'sh — mumkin
            c.rollback()
    finally:
        eng.dispose()
