"""Ochiq katalog: mijoz ilovasi (kirmasdan ham) ishlatadi.

Hamma so'rov foydalanuvchisiz RLS sessiyasida — baza faqat faol va ochiq bizneslarni,
faol xizmatlarni va xodimlarning ochiq profilini (public_staff) beradi.
"""
import math
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_public_db
from app.core.cache import grid, public_cache, ttl
from app.core.config import get_settings
from app.schemas.catalog import (BranchOut, BusinessCard, BusinessDetail, CategoryOut, CityOut, HoursOut, NearbyOut, ProductCategory,
                                 PublicProduct, PublicProducts,
                                 ServiceGroupOut, ServiceOut, StaffOut)
from app.schemas.schedule import SlotsOut
from app.services.slots import available_slots

router = APIRouter(prefix="/catalog", tags=["catalog"])

MAX_RADIUS_M = 50_000
MAX_BBOX_DEG = 1.0          # xarita oynasi ~100 km dan katta bo'lsa — rad (butun bazani yuklab olishga qarshi)

# Biznes hozir ochiqmi — bo'sh vaqtlar bilan bir xil qoida (sql/096): kamida bitta usta hozir ish oynasida
# (jadval ∩ muassasa ish vaqti, kunlik reja hisobga olinadi); ustasiz muassasa — muassasa ish vaqti
_IS_OPEN = "app.business_open_now(b.id)"

_CARD_COLUMNS = f"""
    b.id, b.slug, b.name, c.slug AS category, c.name_uz AS category_name, c.name_ru AS category_name_ru, b.city, b.address,
    ST_Y(b.location::geometry) AS lat, ST_X(b.location::geometry) AS lng,
    b.rating_avg::float AS rating_avg, b.rating_count, b.logo_url,
    (SELECT min(s.price) FROM services s WHERE s.business_id = b.id AND s.is_active) AS min_price,
    (SELECT s.name FROM services s WHERE s.business_id = b.id AND s.is_active ORDER BY s.price, s.id LIMIT 1)
        AS top_service,
    coalesce((SELECT array_agg(x.url) FROM (SELECT p.url FROM business_photos p WHERE p.business_id = b.id
                                             ORDER BY p.sort_order, p.id LIMIT 5) x), '{{}}') AS photos,
    {_IS_OPEN} AS is_open_now,
    -- Xarita belgisi: logo, bo'lmasa birinchi rasmning 128px nusxasi (media.THUMB_SUFFIX); topilmasa ilova ikonka qo'yadi
    coalesce(b.logo_url, (SELECT CASE WHEN p.url ~ '/business/[0-9]+/[0-9a-f]+[.]webp$'
                                      THEN regexp_replace(p.url, '[.]webp$', '_t.webp') ELSE p.url END
                          FROM business_photos p WHERE p.business_id = b.id ORDER BY p.sort_order, p.id LIMIT 1)) AS map_image
"""

_SORTS = {
    "distance": "b.location <-> p.pt",
    "rating": "b.rating_avg DESC, b.rating_count DESC, b.location <-> p.pt",
    "price": "min_price ASC NULLS LAST, b.location <-> p.pt",
}

# Ilovada faqat lokatsiyasi va kamida bitta faol xizmati bor, turi yoqilgan salonlar
_PUBLIC_WHERE = (
    "b.status = 'active' AND b.is_listed AND b.location IS NOT NULL"
    " AND app.has_public_offer(b.id)"            # faol xizmat yoki (dorixona) katalogdagi dori
    " AND EXISTS (SELECT 1 FROM business_categories c0 WHERE c0.id = b.category_id AND c0.is_active"
    "             AND c0.kind <> ALL (coalesce(string_to_array(nullif(current_setting('app.hidden_kinds', true), ''), ','), '{}')))"
)
# Mobil ilova (X-Chronix-Client: mobile) uchun yashirilgan turlar — app/core/client_filter.py.
# O'rnatilmagan yoki bo'sh bo'lsa — '{}' va "<> ALL '{}'" rost: hech narsa yashirilmaydi (NULL hammasini yashirardi).


# x — tarmoqdagi boshqa muassasa (filial) uchun o'sha ochiqlik shartlari
_PUBLIC_WHERE_X = _PUBLIC_WHERE.replace("b.", "x.").replace("c0", "cx")
_CHAIN = "coalesce(b.parent_id, b.id)"
_CHAIN_COLUMNS = f"""
    b.branch_name,
    (SELECT ch.name FROM businesses ch WHERE ch.id = {_CHAIN} AND ch.id <> b.id) AS chain_name,
    (SELECT count(*) FROM businesses x WHERE (x.id = {_CHAIN} OR x.parent_id = {_CHAIN})
        AND {_PUBLIC_WHERE_X})::int AS branch_count
"""
_CARD_COLUMNS = _CARD_COLUMNS + "," + _CHAIN_COLUMNS


def _filters(category: str | None, q: str | None, params: dict) -> str:
    sql = ""
    if category:
        sql += " AND c.slug = :category"
        params["category"] = category
    if q:
        # ILIKE maxsus belgilari ekranlanadi — '%' yoki '_' bilan butun bazani olib bo'lmasin
        params["q"] = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        sql += " AND (b.name ILIKE :q OR EXISTS (SELECT 1 FROM services s WHERE s.business_id = b.id"
        sql += " AND s.is_active AND s.name ILIKE :q))"
    return sql


@router.get("/app-info")
def app_info():
    """Ilova uchun ochiq sozlamalar: qo'llab-quvvatlash kontakti."""
    s = get_settings()
    return {"support_phone": s.support_phone, "support_telegram": s.support_telegram,
            "yandex_maps_key": s.yandex_maps_js_key or None,
            "yandex_maps_panel_key": s.yandex_maps_panel_key or None,
            # Ilova faqat yoqilgan kirish usullarining tugmasini ko'rsatadi
            "login_methods": {"sms": s.sms_login_enabled, "telegram": s.telegram_login_enabled,
                              "google": bool(s.google_web_client_id)},
            "google_web_client_id": s.google_web_client_id or None}


@router.get("/plans")
def public_plans(response: Response, db: Session = Depends(get_public_db)):
    """Faol tariflar va narxlari — taqdimot sayti (boshqa domen) o'qiydi, shuning uchun hammaga ochiq CORS.
    Faqat nom va narx: baza funksiyasi (app.public_billing_plans) boshqa hech narsa bermaydi."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    rows = db.execute(text("SELECT name, name_ru, monthly_fee FROM app.public_billing_plans()")).mappings()
    return [dict(r) for r in rows]


@router.get("/categories", response_model=list[CategoryOut])
def categories(db: Session = Depends(get_public_db)):
    def load():
        rows = db.execute(text("SELECT id, slug, name_uz, name_ru, icon, kind FROM business_categories WHERE is_active "
                               "AND kind <> ALL (coalesce(string_to_array(nullif(current_setting('app.hidden_kinds', true), ''), ','), '{}')) "
                               "ORDER BY sort_order, id"))
        return [CategoryOut(**r) for r in rows.mappings()]
    return public_cache.get_or_set(("categories",), ttl(10), load)


# Viloyat markazlari va yirik shaharlar. Bazadagi "city" matni aralash ("Sergeli tumani", bo'sh) — shuning uchun shahar
# joyidan aniqlanadi: markazdan MAX_RADIUS_M ichidagi ko'rinadigan muassasalar (qidiruvning "Butun shahar" radiusi).
CITIES = (
    ("toshkent", "Toshkent", "Ташкент", 41.3111, 69.2797),
    ("samarqand", "Samarqand", "Самарканд", 39.6542, 66.9597),
    ("buxoro", "Buxoro", "Бухара", 39.7681, 64.4556),
    ("qarshi", "Qarshi", "Карши", 38.8606, 65.7891),
    ("shahrisabz", "Shahrisabz", "Шахрисабз", 39.0578, 66.8342),
    ("termiz", "Termiz", "Термез", 37.2242, 67.2783),
    ("navoiy", "Navoiy", "Навои", 40.0844, 65.3792),
    ("jizzax", "Jizzax", "Джизак", 40.1158, 67.8422),
    ("guliston", "Guliston", "Гулистан", 40.4897, 68.7842),
    ("andijon", "Andijon", "Андижан", 40.7821, 72.3442),
    ("namangan", "Namangan", "Наманган", 40.9983, 71.6726),
    ("fargona", "Farg'ona", "Фергана", 40.3864, 71.7864),
    ("qoqon", "Qo'qon", "Коканд", 40.5286, 70.9425),
    ("urganch", "Urganch", "Ургенч", 41.5500, 60.6333),
    ("nukus", "Nukus", "Нукус", 42.4600, 59.6100),
)


@router.get("/cities", response_model=list[CityOut])
def cities(db: Session = Depends(get_public_db)):
    """Muassasasi bor shaharlar (ko'pi birinchi). Joylashuv tanlovi uchun — yangi shaharda muassasa ochilsa o'zi chiqadi."""
    def load():
        values = ", ".join(f"(:s{i}, :u{i}, :r{i}, :a{i}, :o{i})" for i in range(len(CITIES)))
        params = {"r_m": MAX_RADIUS_M}
        for i, (slug, uz, ru, lat, lng) in enumerate(CITIES):
            params.update({f"s{i}": slug, f"u{i}": uz, f"r{i}": ru, f"a{i}": lat, f"o{i}": lng})
        rows = db.execute(text(f"""
            SELECT t.slug, t.name_uz, t.name_ru, t.lat, t.lng, n.count
              FROM (VALUES {values}) AS t(slug, name_uz, name_ru, lat, lng)
             CROSS JOIN LATERAL (
                   SELECT count(*)::int AS count FROM businesses b
                    WHERE {_PUBLIC_WHERE}
                      AND ST_DWithin(b.location, ST_SetSRID(ST_MakePoint(t.lng, t.lat), 4326)::geography, :r_m)) n
             WHERE n.count > 0
             ORDER BY n.count DESC, t.name_uz
        """), params).mappings()
        return [CityOut(**r) for r in rows]
    return public_cache.get_or_set(("cities",), ttl(5), load)


@router.get("/businesses/nearby", response_model=NearbyOut)
def nearby(
    lat: float = Query(ge=-90, le=90),
    lng: float = Query(ge=-180, le=180),
    radius_m: int = Query(5000, ge=100, le=MAX_RADIUS_M),
    category: str | None = Query(None, max_length=40),
    q: str | None = Query(None, min_length=2, max_length=60),
    open_now: bool = False,
    sort: Literal["distance", "rating", "price"] = "distance",
    max_price: int | None = Query(None, ge=1),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0, le=1000),
    db: Session = Depends(get_public_db),
):
    """Joriy joylashuvga yaqin bizneslar. Standart tartib masofa bo'yicha (PostGIS, GIST indeks).
    Natija 30 s keshlanadi: nuqta ~110 m to'rga yaxlitlanadi (masofa xatosi ≤ ~80 m)."""
    lat, lng = grid(lat), grid(lng)
    key = ("nearby", lat, lng, radius_m, category, q, open_now, sort, max_price, limit, offset)
    return public_cache.get_or_set(key, ttl(), lambda: _nearby(db, lat, lng, radius_m, category, q, open_now, sort,
                                                                max_price, limit, offset))


def _nearby(db: Session, lat: float, lng: float, radius_m: int, category: str | None, q: str | None, open_now: bool,
            sort: str, max_price: int | None, limit: int, offset: int) -> NearbyOut:
    params = {"lat": lat, "lng": lng, "r": radius_m, "limit": limit, "offset": offset, "max_price": max_price}
    price = """AND EXISTS (SELECT 1 FROM services s WHERE s.business_id = b.id AND s.is_active
                            AND s.price <= :max_price)""" if max_price else ""
    where = f"""
        FROM businesses b
        JOIN business_categories c ON c.id = b.category_id
        CROSS JOIN (SELECT ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography AS pt) p
        WHERE {_PUBLIC_WHERE} AND ST_DWithin(b.location, p.pt, :r)
        {_filters(category, q, params)}
        {"AND " + _IS_OPEN if open_now else ""}
        {price}
    """
    total = db.scalar(text(f"SELECT count(*) {where}"), params)
    rows = db.execute(text(f"""
        SELECT {_CARD_COLUMNS}, round(ST_Distance(b.location, p.pt))::int AS distance_m
        {where}
        ORDER BY {_SORTS[sort]}
        LIMIT :limit OFFSET :offset
    """), params).mappings()
    return NearbyOut(items=[BusinessCard(**r) for r in rows], total=total, radius_m=radius_m)


@router.get("/businesses/in-bounds", response_model=list[BusinessCard])
def in_bounds(
    sw_lat: float = Query(ge=-90, le=90), sw_lng: float = Query(ge=-180, le=180),
    ne_lat: float = Query(ge=-90, le=90), ne_lng: float = Query(ge=-180, le=180),
    category: str | None = Query(None, max_length=40),
    limit: int = Query(200, ge=1, le=300),
    db: Session = Depends(get_public_db),
):
    """Yandex xarita ko'rinib turgan oyna (janubi-g'arbiy va shimoli-sharqiy burchak) ichidagi belgilar."""
    if not (sw_lat < ne_lat and sw_lng < ne_lng):
        raise HTTPException(422, detail={"code": "invalid_bounds", "message": "Xarita chegaralari noto'g'ri"})
    if ne_lat - sw_lat > MAX_BBOX_DEG or ne_lng - sw_lng > MAX_BBOX_DEG:
        raise HTTPException(422, detail={"code": "bounds_too_large", "message": "Xaritani kattalashtiring"})
    # Oyna 0.005° (~500 m) to'rga TASHQARIGA kengaytiriladi: natija ko'rinib turgan hududni to'liq qamraydi va
    # xaritani biroz surgan mijozlar bitta keshdan foydalanadi
    step = 0.005
    sw_lat, sw_lng = math.floor(sw_lat / step) * step, math.floor(sw_lng / step) * step
    ne_lat, ne_lng = math.ceil(ne_lat / step) * step, math.ceil(ne_lng / step) * step
    key = ("in-bounds", round(sw_lat, 4), round(sw_lng, 4), round(ne_lat, 4), round(ne_lng, 4), category, limit)
    return public_cache.get_or_set(key, ttl(), lambda: _in_bounds(db, sw_lat, sw_lng, ne_lat, ne_lng, category, limit))


def _in_bounds(db: Session, sw_lat: float, sw_lng: float, ne_lat: float, ne_lng: float, category: str | None,
               limit: int) -> list[BusinessCard]:
    params = {"w": sw_lng, "s": sw_lat, "e": ne_lng, "n": ne_lat, "limit": limit}
    rows = db.execute(text(f"""
        SELECT {_CARD_COLUMNS}
          FROM businesses b JOIN business_categories c ON c.id = b.category_id
         WHERE {_PUBLIC_WHERE}
           AND b.location && ST_MakeEnvelope(:w, :s, :e, :n, 4326)::geography
           {_filters(category, None, params)}
         ORDER BY b.rating_avg DESC, b.id
         LIMIT :limit
    """), params).mappings().all()
    # Xarita belgisidagi "Aksiya" urg'usi: bugun amaldagi Hot Slots qoidasi yoki ochiq promokodning eng kattasi
    ids = [r["id"] for r in rows]
    promo: dict[int, int] = {}
    if ids:
        for r in db.execute(text("""
            SELECT business_id, max(percent)::int AS p FROM (
                SELECT business_id, percent FROM app.public_hot_rules(:ids)
                UNION ALL SELECT business_id, percent FROM app.public_promo_codes(:ids)) x
             GROUP BY business_id"""), {"ids": ids}).mappings():
            promo[r["business_id"]] = r["p"]
    return [BusinessCard(**r, promo_percent=promo.get(r["id"])) for r in rows]


@router.get("/slots", response_model=SlotsOut)
def slots(member_id: int = Query(ge=1), service_id: int = Query(ge=1), day: date = Query(alias="date"),
          step: int = Query(default=30), db: Session = Depends(get_public_db)):
    """Tanlangan usta va xizmat uchun shu kundagi bo'sh vaqtlar."""
    return available_slots(db, member_id, service_id, day, step)


@router.get("/businesses/{slug}/products", response_model=PublicProducts)
def public_products(slug: str, q: str | None = Query(default=None, max_length=60),
                    category: str | None = Query(default=None, max_length=80),
                    limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
                    db: Session = Depends(get_public_db)):
    """Dorixona katalogi: nomi, kategoriyasi, narxi, holati (bor/kam/tugagan). Tannarx va aniq qoldiq yo'q."""
    term = (q or "").strip()
    pattern = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") if term else None
    items = db.execute(text("SELECT * FROM app.public_products(:s, :q, :c, :l, :o)"),
                       {"s": slug, "q": pattern, "c": category, "l": limit, "o": offset}).mappings()
    cats = db.execute(text("SELECT * FROM app.public_product_categories(:s)"), {"s": slug}).mappings()
    return PublicProducts(items=[PublicProduct(**r) for r in items],
                          categories=[ProductCategory(**c) for c in cats])


@router.get("/businesses/{slug}", response_model=BusinessDetail)
def business_detail(slug: str, db: Session = Depends(get_public_db)):
    """Biznes sahifasi: ma'lumot, ish soatlari, rasmlar, xizmatlar (kategoriya bo'yicha), ustalar. 30 s kesh."""
    return public_cache.get_or_set(("business", slug), ttl(), lambda: _business_detail(db, slug))


def _business_detail(db: Session, slug: str) -> BusinessDetail:
    b = db.execute(text(f"""
        SELECT b.id, b.slug, b.name, b.description, c.slug AS category, c.name_uz AS category_name, c.name_ru AS category_name_ru,
               c.kind, b.phone, b.city, b.address, b.logo_url, b.cover_url,
               ST_Y(b.location::geometry) AS lat, ST_X(b.location::geometry) AS lng,
               b.rating_avg::float AS rating_avg, b.rating_count, {_IS_OPEN} AS is_open_now, b.is_solo_mode AS solo,
               {_CHAIN} AS chain_id, {_CHAIN_COLUMNS}
          FROM businesses b JOIN business_categories c ON c.id = b.category_id
         WHERE b.slug = :slug AND {_PUBLIC_WHERE}
    """), {"slug": slug}).mappings().first()
    if b is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Biznes topilmadi"})
    bid = b["id"]

    # Mijozga ko'rinadigan ish vaqti — bron qilsa bo'ladigan vaqt bilan bir xil (sql/096): panel "Ish vaqti" va
    # ustalar "Ish jadvali" kesishmasi; ilova "bugun 00:00–20:00" deb, bron 12:00 da tugab qolmaydi
    hours = db.execute(text("SELECT weekday, opens_at, closes_at FROM app.business_week_hours(:b)"), {"b": bid}).mappings()
    photos = db.scalars(text("SELECT url FROM business_photos WHERE business_id = :b ORDER BY sort_order, id"),
                        {"b": bid}).all()

    services = db.execute(text("""
        SELECT s.id, s.name, s.name_ru, s.description, s.duration_min, s.price,
               sc.id AS category_id, coalesce(sc.name, 'Boshqa') AS category_name,
               CASE WHEN sc.id IS NULL THEN 'Прочее' ELSE sc.name_ru END AS category_name_ru,
               coalesce(sc.sort_order, 32767) AS cat_order
          FROM services s LEFT JOIN service_categories sc ON sc.id = s.category_id
         WHERE s.business_id = :b AND s.is_active
         ORDER BY cat_order, category_name, s.name
    """), {"b": bid}).mappings().all()
    groups: dict[int | None, ServiceGroupOut] = {}
    for s in services:
        g = groups.setdefault(s["category_id"], ServiceGroupOut(category_id=s["category_id"],
                                                                category_name=s["category_name"],
                                                                category_name_ru=s["category_name_ru"], services=[]))
        g.services.append(ServiceOut(**{k: s[k] for k in ("id", "name", "name_ru", "description", "duration_min", "price")}))

    staff = db.execute(text("""
        SELECT ps.member_id, ps.full_name, ps.title, ps.bio, ps.photo_url, ps.rating_avg::float AS rating_avg,
               ps.rating_count,
               coalesce((SELECT array_agg(ms.service_id ORDER BY ms.service_id) FROM member_services ms
                          JOIN services s ON s.id = ms.service_id AND s.is_active
                         WHERE ms.member_id = ps.member_id), '{}') AS service_ids
          FROM public_staff ps
         WHERE ps.business_id = :b
         ORDER BY ps.rating_avg DESC, ps.full_name
    """), {"b": bid}).mappings()

    # Shu tarmoqning ilovada ko'rinadigan boshqa filiallari — mijoz o'ziga qulayini tanlaydi
    branches = db.execute(text(f"""
        SELECT b.id, b.slug, b.name, b.branch_name, b.city, b.address,
               ST_Y(b.location::geometry) AS lat, ST_X(b.location::geometry) AS lng,
               b.rating_avg::float AS rating_avg, b.rating_count, {_IS_OPEN} AS is_open_now
          FROM businesses b
         WHERE (b.id = :chain OR b.parent_id = :chain) AND b.id <> :b AND {_PUBLIC_WHERE}
         ORDER BY b.parent_id NULLS FIRST, b.branch_name NULLS LAST, b.name
    """), {"chain": b["chain_id"], "b": bid}).mappings()

    return BusinessDetail(**b, hours=[HoursOut(**h) for h in hours], photos=list(photos),
                          service_groups=list(groups.values()), staff=[StaffOut(**s) for s in staff],
                          branches=[BranchOut(**r) for r in branches])
