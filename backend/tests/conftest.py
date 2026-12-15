"""Testlar haqiqiy PostgreSQL (+PostGIS) da ishlaydi.

TEST_PG_ADMIN_URL — superuser ulanishi (standart: postgres@127.0.0.1:55432).
Har ishga tushirishda `platform_test` bazasi noldan yaratiladi.
"""
import itertools
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ADMIN_URL = os.environ.get("TEST_PG_ADMIN_URL", "postgresql+psycopg://postgres@127.0.0.1:55432/postgres")
DB_NAME = "platform_test"
BACKEND = Path(__file__).resolve().parents[1]

_admin = make_url(ADMIN_URL)
_host = f"{_admin.host}:{_admin.port or 5432}"
os.environ.update({
    "ENV": "test",
    "IP_GUARD_ENABLED": "false",                  # test_ip_guard.py o'zi yoqadi (testlar bitta "IP"dan ko'p so'rov)
    "SUPERADMIN_2FA": "false",                    # test_superadmin_2fa.py o'zi yoqadi
    "PUBLIC_CACHE_TTL": "0",                      # katalog keshi testlarda o'chiq (test_cache.py o'zi yoqadi)
    "DATABASE_URL": f"postgresql+psycopg://app_api:test_api_Pw_123@{_host}/{DB_NAME}",
    "AUTH_DATABASE_URL": f"postgresql+psycopg://app_auth:test_auth_Pw_123@{_host}/{DB_NAME}",
    "WORKER_DATABASE_URL": f"postgresql+psycopg://app_worker:test_worker_Pw_123@{_host}/{DB_NAME}",
    "MIGRATION_DATABASE_URL": _admin.set(database=DB_NAME).render_as_string(hide_password=False),
    "JWT_SECRET": "test-secret-0123456789-abcdefghijklmnop",
    "SMS_PROVIDER": "console",
    "MEDIA_DIR": str(BACKEND / ".pytest_media"),
    "ADMIN_PANEL_HOSTS": '["ega.test.chronix.local"]',
    "BUSINESS_PANEL_HOSTS": '["www.test.chronix.local"]',
    "MEDIA_BASE_URL": "https://test.chronix.local/media",
})


def _recreate_database():
    engine = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with engine.connect() as c:
        c.exec_driver_sql(f'DROP DATABASE IF EXISTS "{DB_NAME}" WITH (FORCE)')
        c.exec_driver_sql(f'CREATE DATABASE "{DB_NAME}"')
        # Prod bazasi UTC da ishlaydi — testlar ham (vaqt mintaqasiga bog'liq xatolar shu yerda ushlansin)
        c.exec_driver_sql(f"ALTER DATABASE \"{DB_NAME}\" SET timezone TO 'UTC'")
    engine.dispose()


MIGRATED_CATEGORIES: dict[str, tuple[bool, str]] = {}


@pytest.fixture(scope="session", autouse=True)
def database():
    from alembic import command
    from alembic.config import Config

    _recreate_database()
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    command.upgrade(cfg, "head")

    # Migratsiyalardan keyingi holat (masalan, 031: dorixona/klinika vaqtincha yashirin) — alohida tekshiriladi.
    # Testlar esa barcha turlarni sinaydi: funksiyalar kodda qoladi, faqat prod'da yashiringan.
    engine = create_engine(_admin.set(database=DB_NAME))
    with engine.begin() as c:
        MIGRATED_CATEGORIES.update({r.slug: (r.is_active, r.name_uz) for r in c.exec_driver_sql(
            "SELECT slug, is_active, name_uz FROM business_categories")})
        c.exec_driver_sql("UPDATE business_categories SET is_active = TRUE")
    engine.dispose()

    from app.cli import create_superadmin, setup_roles
    setup_roles()
    create_superadmin("+998900000001", "Super Admin", "SuperPass123")
    yield dict(MIGRATED_CATEGORIES)


@pytest.fixture(scope="session")
def client(database):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


_phones = itertools.count(1001)


def new_phone() -> str:
    return f"+99891{next(_phones):07d}"


def auth_header(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def otp_login(client, phone: str, name: str = "Test Foydalanuvchi") -> dict:
    r = client.post("/api/v1/auth/otp/request", json={"phone": phone})
    assert r.status_code == 200, r.text
    code = r.json()["dev_code"]
    r = client.post("/api/v1/auth/otp/verify", json={"phone": phone, "code": code, "full_name": name})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture(scope="session")
def superadmin(client) -> dict:
    r = client.post("/api/v1/auth/login", json={"phone": "+998900000001", "password": "SuperPass123"})
    assert r.status_code == 200, r.text
    return r.json()


def create_business(client, superadmin, *, modules=("booking",), lat=41.2995, lng=69.2401,
                    category_id=1, name=None, open_sunday=True) -> dict:
    """Biznes + egasi. Qaytaradi: id, slug, owner tokenlari, owner_member_id.

    open_sunday: haqiqiy standart dushanba–shanba (yakshanba yopiq). Testlarda yakshanba ham ochiq qilinadi —
    "ertaga/N kundan keyin" bron qiladigan testlar hafta kuniga bog'liq bo'lmasin (shanba kuni yiqilmasin).
    Ish vaqti qoidasining o'zini tekshiradigan testlar open_sunday=False beradi."""
    owner_phone = new_phone()
    slug = f"biz-{owner_phone[-7:]}"
    r = client.post("/api/v1/superadmin/businesses", headers=auth_header(superadmin), json={
        "name": name or f"Salon {slug}", "slug": slug, "category_id": category_id, "city": "Toshkent",
        "lat": lat, "lng": lng, "owner_phone": owner_phone, "owner_full_name": "Salon Egasi",
        "modules": list(modules),
    })
    assert r.status_code == 201, r.text
    biz = r.json()
    if open_sunday:
        eng = create_engine(_test_settings_url())
        with eng.begin() as c:
            c.execute(text("INSERT INTO business_hours (business_id, weekday, opens_at, closes_at) "
                           "SELECT business_id, 7, opens_at, closes_at FROM business_hours "
                           "WHERE business_id = :b AND weekday = 1 ON CONFLICT DO NOTHING"), {"b": biz["id"]})
        eng.dispose()
    return {"id": biz["id"], "slug": slug, "owner_member_id": biz["owner_member_id"],
            "owner": otp_login(client, owner_phone)}


def add_member(client, business, role: str, actor: dict | None = None) -> dict:
    phone = new_phone()
    r = client.post(f"/api/v1/businesses/{business['id']}/members",
                    headers=auth_header(actor or business["owner"]),
                    json={"phone": phone, "full_name": f"Xodim {role}", "role": role, "title": role})
    assert r.status_code == 201, r.text
    return {"member": r.json(), "tokens": otp_login(client, phone)}


def approve_location(client, superadmin, business_id):
    """Direktor saqlagan joyni Super Admin tasdiqlaydi (sql/089)."""
    h = auth_header(superadmin)
    rows = client.get("/api/v1/superadmin/location-requests", headers=h).json()
    q = next(b["location_request"]["id"] for b in rows if b["id"] == business_id)
    r = client.post(f"/api/v1/superadmin/location-requests/{q}/approve", headers=h)
    assert r.status_code == 204, r.text


def _test_settings_url() -> str:
    from app.core.config import get_settings
    return get_settings().migration_database_url


def without_business_hours(business: dict) -> dict:
    """Muassasa ish vaqtisiz: bron faqat usta jadvali bo'yicha (sql/096 dagi qoida). Usta jadvalini tekshiradigan
    eski testlar kun/soatga bog'liq bo'lmasin — aks holda tunda yoki yakshanbada yiqilardi (2026-12-16)."""
    from sqlalchemy import text as _text
    from app.core.config import get_settings
    eng = create_engine(get_settings().migration_database_url)
    with eng.begin() as c:
        c.execute(_text("DELETE FROM business_hours WHERE business_id = :b"), {"b": business["id"]})
    eng.dispose()
    return business
