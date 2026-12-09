"""Ombor. Qoldiqni faqat harakatlar o'zgartiradi, qoidalar sql/014_inventory.sql triggerlarida."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.schemas.inventory import (BarcodeLookupOut, BarcodeSuggestion, BulkProductsIn, BulkProductsOut, BulkRowResult, CountIn, InventorySummary,
                                   MovementIn, MovementOut, ProductCreate, ProductIn, ProductOut, ProductTemplateOut,
                                   ProductUpdate, StaffStockIn, StaffStockMoveOut, StaffStockOut)
from app.services import audit
from app.services.barcode_lookup import lookup_external
from app.services.product_templates import normalize_name, normalize_unit, templates_for

router = APIRouter(prefix="/businesses/{business_id}", tags=["inventory"])

_view = require_permission("inventory.view")
_manage = require_permission("inventory.manage")

_NOT_FOUND = HTTPException(404, detail={"code": "not_found", "message": "Mahsulot topilmadi"})

_LOW = "p.is_active AND p.min_qty > 0 AND p.current_qty <= p.min_qty"
_PRODUCT_SELECT = f"""
    SELECT p.id, p.name, p.sku, p.category, p.barcode, p.unit, p.cost_price, p.sale_price, p.min_qty, p.current_qty, p.is_active,
           {_LOW} AS is_low
      FROM products p
"""
_MOVEMENT_SELECT = """
    SELECT s.id, s.product_id, p.name AS product_name, p.unit, s.type::text AS type, s.qty, s.unit_cost, s.note,
           u.full_name AS created_by_name, s.created_at
      FROM stock_movements s
      JOIN products p  ON p.id = s.product_id
      LEFT JOIN users u ON u.id = s.created_by
"""
# Chiqim turlari ombordan kamaytiradi. Mijoz musbat miqdor yuboradi, belgini server qo'yadi.
_SIGN = {"purchase": 1, "usage": -1, "write_off": -1}


def _product(db: Session, business_id: int, product_id: int) -> ProductOut:
    row = db.execute(text(f"{_PRODUCT_SELECT} WHERE p.id = :id AND p.business_id = :b"),
                     {"id": product_id, "b": business_id}).mappings().first()
    if row is None:
        raise _NOT_FOUND
    return ProductOut(**row)


def _clean(body: ProductIn) -> dict:
    return {"name": normalize_name(body.name), "sku": (body.sku or "").strip() or None, "unit": normalize_unit(body.unit),
            "category": (body.category or "").strip() or None, "barcode": body.barcode or None,
            "cost": body.cost_price, "sale": body.sale_price, "min": body.min_qty}


@router.get("/inventory/summary", response_model=InventorySummary)
def summary(business_id: int = Depends(_view), db: Session = Depends(get_db)):
    """Kam qolganlar soni hamma mahsulotdan, ro'yxat esa eng qisqasidan 5 ta."""
    totals = db.execute(text(f"""
        SELECT count(*)::int AS products, count(*) FILTER (WHERE {_LOW})::int AS low_count,
               coalesce(sum(p.current_qty * p.cost_price), 0)::bigint AS stock_value
          FROM products p WHERE p.business_id = :b AND p.is_active
    """), {"b": business_id}).mappings().one()
    low = db.execute(text(f"""{_PRODUCT_SELECT} WHERE p.business_id = :b AND {_LOW}
         ORDER BY p.current_qty / p.min_qty, p.name LIMIT 5
    """), {"b": business_id}).mappings()
    return InventorySummary(**totals, low=[ProductOut(**r) for r in low])


@router.get("/products", response_model=list[ProductOut])
def list_products(q: str = Query(default="", max_length=60),
                  show: Literal["active", "low", "inactive"] = "active",
                  limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
                  business_id: int = Depends(_view), db: Session = Depends(get_db)):
    pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_") + "%"
    condition = {"active": "p.is_active", "low": _LOW, "inactive": "NOT p.is_active"}[show]
    rows = db.execute(text(_PRODUCT_SELECT + rf"""
         WHERE p.business_id = :b AND {condition}
           AND (p.name ILIKE :p ESCAPE '\' OR coalesce(p.sku, '') ILIKE :p ESCAPE '\'
                OR coalesce(p.barcode, '') = :exact OR coalesce(p.category, '') ILIKE :p ESCAPE '\')
         ORDER BY p.name, p.id
         LIMIT :limit OFFSET :offset
    """), {"b": business_id, "p": pattern, "exact": q.strip(), "limit": limit, "offset": offset}).mappings()
    return [ProductOut(**r) for r in rows]


@router.get("/products/by-barcode/{barcode}", response_model=ProductOut)
def product_by_barcode(barcode: str = Path(pattern=r"^[0-9A-Za-z-]{4,64}$"), business_id: int = Depends(_view),
                       db: Session = Depends(get_db)):
    """Skaner o'qigan kod bo'yicha aniq qidiruv (veb-panel kamerasi, kelgusida mobil ilova).
    Yashirilgan mahsulot ham qaytadi (is_active=false) — aks holda "yangi mahsulot" deb qayta qo'shilib,
    kod takrorlanishi xatosiga uchrardi. Topilmasa 404 — mijoz "yangi mahsulot qo'shish"ni taklif qiladi."""
    row = db.execute(text(f"{_PRODUCT_SELECT} WHERE p.business_id = :b AND p.barcode = :c"),
                     {"b": business_id, "c": barcode}).mappings().first()
    if row is None:
        raise _NOT_FOUND
    return ProductOut(**row)


# Bazadagi nom ham xuddi shunday solishtiriladi: "Shpris  5 ml" va "shpris 5 ml" — bitta mahsulot
_NAME_KEY = "lower(regexp_replace(btrim(p.name), '\\s+', ' ', 'g'))"


def _name_key(name: str) -> str:
    return normalize_name(name).lower()


@router.get("/products/templates", response_model=list[ProductTemplateOut])
def product_templates(business_id: int = Depends(_manage), db: Session = Depends(get_db)):
    """Muassasa turiga mos tayyor ro'yxat (LOR, stomatologiya, klinika, dorixona, salon...). Omborda bori belgilanadi."""
    slug = db.scalar(text("""
        SELECT c.slug FROM businesses b JOIN business_categories c ON c.id = b.category_id WHERE b.id = :b
    """), {"b": business_id})
    existing = set(db.scalars(text(f"SELECT {_NAME_KEY} FROM products p WHERE p.business_id = :b"), {"b": business_id}))
    return [ProductTemplateOut(name=n, category=c, unit=u, min_qty=m, exists=_name_key(n) in existing)
            for n, c, u, m in templates_for(slug)]


@router.get("/products/categories", response_model=list[str])
def product_categories(business_id: int = Depends(_view), db: Session = Depends(get_db)):
    """Kategoriya maydoni uchun taklif: shu muassasada ishlatilganlar (bir xil yozilsin)."""
    return list(db.scalars(text("""
        SELECT category FROM products WHERE business_id = :b AND category IS NOT NULL
         GROUP BY category ORDER BY count(*) DESC, category LIMIT 100
    """), {"b": business_id}))


_FIELD_LABELS = {"name": "Nomi (2–120 belgi)", "unit": "O'lchov birligi", "cost_price": "Tan narxi",
                 "sale_price": "Sotuv narxi", "min_qty": "Kam qolish chegarasi", "initial_qty": "Miqdor",
                 "barcode": "Shtrix-kod (4–64 ta harf/raqam)", "sku": "Kodi", "category": "Kategoriya"}


def _row_error(e: ValidationError) -> str:
    fields = []
    for err in e.errors():
        f = str(err["loc"][0]) if err["loc"] else ""
        label = _FIELD_LABELS.get(f, f)
        if label not in fields:
            fields.append(label)
    return "Noto'g'ri qiymat: " + ", ".join(fields)


@router.post("/products/bulk", response_model=BulkProductsOut)
def create_products_bulk(body: BulkProductsIn, business_id: int = Depends(_manage), db: Session = Depends(get_db)):
    """Ko'p mahsulotni bir so'rovda qo'shish. Har qator alohida tekshiriladi:
    - xato qiymat (manfiy narx, bo'sh nom...) -> invalid, qolganlari qo'shilaveradi;
    - omborda yoki shu ro'yxatda takrorlangan nom -> duplicate (qoldiq ikki mahsulotga bo'linib ketmasin);
    - shtrix-kod boshqa mahsulotda -> invalid.
    Miqdor (initial_qty) kirim harakati sifatida yoziladi — qoldiq faqat harakatlar orqali o'zgaradi."""
    names = set(db.scalars(text(f"SELECT {_NAME_KEY} FROM products p WHERE p.business_id = :b"), {"b": business_id}))
    codes = set(db.scalars(text("SELECT barcode FROM products WHERE business_id = :b AND barcode IS NOT NULL"),
                           {"b": business_id}))
    batch_names: set[str] = set()
    rows: list[BulkRowResult] = []
    for i, raw in enumerate(body.items):
        try:
            item = ProductCreate.model_validate(raw)
        except ValidationError as e:
            rows.append(BulkRowResult(row=i, status="invalid", message=_row_error(e)))
            continue
        key = _name_key(item.name)
        if len(key) < 2:
            rows.append(BulkRowResult(row=i, status="invalid", message="Noto'g'ri qiymat: Nomi (2–120 belgi)"))
            continue
        if key in names or key in batch_names:
            rows.append(BulkRowResult(row=i, status="duplicate",
                                      message="Omborda allaqachon bor" if key in names else "Ro'yxatda takrorlangan"))
            continue
        if item.barcode and item.barcode in codes:
            rows.append(BulkRowResult(row=i, status="invalid", message="Bu shtrix-kod boshqa mahsulotda bor"))
            continue
        try:
            with db.begin_nested():           # bir vaqtda boshqa oynadan qo'shilsa — faqat shu qator o'tkaziladi
                product_id = db.scalar(text("""
                    INSERT INTO products (business_id, name, sku, category, barcode, unit, cost_price, sale_price, min_qty)
                    VALUES (:b, :name, :sku, :category, :barcode, :unit, :cost, :sale, :min) RETURNING id
                """), {"b": business_id, **_clean(item)})
                if item.initial_qty > 0:
                    _insert_movement(db, business_id, product_id, "purchase", item.initial_qty, item.cost_price, None)
        except IntegrityError:
            rows.append(BulkRowResult(row=i, status="duplicate", message="Omborda allaqachon bor"))
            continue
        batch_names.add(key)
        if item.barcode:
            codes.add(item.barcode)
        audit.log(db, business_id, "create", "product", product_id, {"bulk": True})
        _learn(db, business_id, item)
        rows.append(BulkRowResult(row=i, status="created", product_id=product_id))
    db.commit()
    count = lambda s: sum(r.status == s for r in rows)      # noqa: E731
    return BulkProductsOut(created=count("created"), duplicates=count("duplicate"), invalid=count("invalid"), rows=rows)


_EXTERNAL_MISS_TTL_DAYS = 7      # topilmagan kod tashqi manbadan 7 kunda bir qayta so'raladi


def _learn(db: Session, business_id: int, item: ProductIn) -> None:
    """Kod bilan saqlangan mahsulot nomini eslab qoladi (sql/077) — keyingi safar skaner shu nomni taklif qiladi."""
    if item.barcode:
        c = _clean(item)
        db.execute(text("SELECT app.barcode_learn(:b, :code, :name, :unit, :category)"),
                   {"b": business_id, "code": item.barcode, "name": c["name"], "unit": c["unit"], "category": c["category"]})


@router.get("/products/barcode-lookup/{barcode}", response_model=BarcodeLookupOut)
def barcode_lookup(barcode: str = Path(pattern=r"^[0-9A-Za-z-]{4,64}$"), business_id: int = Depends(_manage),
                   db: Session = Depends(get_db)):
    """Skaner: 1) omborda bormi; 2) shu muassasa yoki kamida 2 ta muassasa avval bergan nom; 3) tashqi manba keshi;
    4) ochiq bazalardan (qisqa timeout). Hech biri topmasa — bo'sh javob, oyna qo'lda yozishga o'tadi."""
    row = db.execute(text(f"{_PRODUCT_SELECT} WHERE p.business_id = :b AND p.barcode = :c"),
                     {"b": business_id, "c": barcode}).mappings().first()
    if row is not None:
        return BarcodeLookupOut(product=ProductOut(**row))
    hit = db.execute(text("""
        SELECT name, unit, category, source, fetched_at >= now() - make_interval(days => :ttl) AS fresh
          FROM app.barcode_suggest(:b, :c)
    """), {"b": business_id, "c": barcode, "ttl": _EXTERNAL_MISS_TTL_DAYS}).mappings().first()
    if hit is not None and hit["name"]:
        return BarcodeLookupOut(suggestion=BarcodeSuggestion(name=hit["name"], unit=hit["unit"],
                                                             category=hit["category"], source=hit["source"]))
    if hit is not None and hit["fresh"]:            # yaqinda so'ralgan va topilmagan
        return BarcodeLookupOut()
    found = lookup_external(barcode)
    if found.result is None and not found.definitive:
        return BarcodeLookupOut()        # ichki kod, izlash o'chiq yoki tarmoq xatosi — "topilmadi" keshlanmaydi
    name, category, source = found.result if found.result else (None, None, "none")
    db.execute(text("SELECT app.barcode_external_save(:b, :c, :n, :cat, :s)"),
               {"b": business_id, "c": barcode, "n": name, "cat": category, "s": source})
    db.commit()
    return BarcodeLookupOut(suggestion=BarcodeSuggestion(name=name, category=category, source=source) if name else None)


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductCreate, business_id: int = Depends(_manage), db: Session = Depends(get_db)):
    if db.scalar(text(f"SELECT 1 FROM products p WHERE p.business_id = :b AND {_NAME_KEY} = :k"),
                 {"b": business_id, "k": _name_key(body.name)}):
        raise HTTPException(409, detail={"code": "already_exists", "message": "Bu nomdagi mahsulot omborda allaqachon bor"})
    product_id = db.scalar(text("""
        INSERT INTO products (business_id, name, sku, category, barcode, unit, cost_price, sale_price, min_qty)
        VALUES (:b, :name, :sku, :category, :barcode, :unit, :cost, :sale, :min) RETURNING id
    """), {"b": business_id, **_clean(body)})
    audit.log(db, business_id, "create", "product", product_id)
    _learn(db, business_id, body)
    if body.initial_qty > 0:        # mahsulot va birinchi kirim bitta tranzaksiyada: yarim saqlanib qolmaydi
        _insert_movement(db, business_id, product_id, "purchase", body.initial_qty, body.cost_price, None)
    db.commit()
    return _product(db, business_id, product_id)


@router.put("/products/{product_id}", response_model=ProductOut)
def update_product(body: ProductUpdate, product_id: int = Path(ge=1), business_id: int = Depends(_manage),
                   db: Session = Depends(get_db)):
    updated = db.execute(text("""
        UPDATE products
           SET name = :name, sku = :sku, category = :category, barcode = :barcode, unit = :unit,
               cost_price = :cost, sale_price = :sale, min_qty = :min,
               is_active = :active
         WHERE id = :id AND business_id = :b
    """), {"id": product_id, "b": business_id, "active": body.is_active, **_clean(body)}).rowcount
    if not updated:
        raise _NOT_FOUND
    _learn(db, business_id, body)
    audit.log(db, business_id, "update", "product", product_id,
              {"cost_price": body.cost_price, "sale_price": body.sale_price, "is_active": body.is_active})
    db.commit()
    return _product(db, business_id, product_id)


def _insert_movement(db: Session, business_id: int, product_id: int, kind: str, qty, unit_cost, note) -> None:
    db.execute(text("""
        INSERT INTO stock_movements (business_id, product_id, type, qty, unit_cost, note)
        VALUES (:b, :p, CAST(:t AS stock_move_type), :q, :c, :n)
    """), {"b": business_id, "p": product_id, "t": kind, "q": qty, "c": unit_cost, "n": note})
    audit.log(db, business_id, kind, "product", product_id, {"qty": str(qty)})


@router.post("/products/{product_id}/movements", response_model=ProductOut, status_code=201)
def add_movement(body: MovementIn, product_id: int = Path(ge=1), business_id: int = Depends(_manage),
                 db: Session = Depends(get_db)):
    """Kirim, ishlatish yoki hisobdan chiqarish. Hisobdan chiqarishda sabab majburiy."""
    _product(db, business_id, product_id)
    note = (body.note or "").strip() or None
    if body.type == "write_off" and (note is None or len(note) < 3):
        raise HTTPException(422, detail={"code": "reason_required", "message": "Sababini yozing"})
    _insert_movement(db, business_id, product_id, body.type, _SIGN[body.type] * body.qty, body.unit_cost, note)
    db.commit()
    return _product(db, business_id, product_id)


@router.post("/products/{product_id}/count", response_model=ProductOut, status_code=201)
def count_stock(body: CountIn, product_id: int = Path(ge=1), business_id: int = Depends(_manage),
                db: Session = Depends(get_db)):
    """Sanoq. Qator qulflanadi: shu orada boshqa chiqim bo'lsa, farq eskirgan qoldiqdan hisoblanmaydi."""
    current = db.scalar(text("SELECT current_qty FROM products WHERE id = :id AND business_id = :b FOR UPDATE"),
                        {"id": product_id, "b": business_id})
    if current is None:
        raise _NOT_FOUND
    delta = body.counted - current
    if delta == 0:
        raise HTTPException(409, detail={"code": "no_difference", "message": "Qoldiq farq qilmaydi"})
    _insert_movement(db, business_id, product_id, "adjustment", delta, None, body.note.strip())
    db.commit()
    return _product(db, business_id, product_id)


@router.get("/stock-movements", response_model=list[MovementOut])
def list_movements(product_id: int | None = Query(default=None, ge=1), limit: int = Query(default=50, ge=1, le=100),
                   offset: int = Query(default=0, ge=0), business_id: int = Depends(_view),
                   db: Session = Depends(get_db)):
    rows = db.execute(text(f"""{_MOVEMENT_SELECT}
         WHERE s.business_id = :b AND (CAST(:p AS bigint) IS NULL OR s.product_id = :p)
         ORDER BY s.created_at DESC, s.id DESC
         LIMIT :limit OFFSET :offset
    """), {"b": business_id, "p": product_id, "limit": limit, "offset": offset}).mappings()
    return [MovementOut(**r) for r in rows]


# ─── Xodimlarga taqsimlash (sql/075) ─────────────────────────────────────────
# Qoidalar bazada (app.staff_stock_move): kim beradi/sarflaydi, yetarlilik, ombor bilan bog'liqlik.
# Ko'rish RLS bilan: 'inventory.view' borlar — hammaniki, oddiy xodim — faqat o'ziniki.

def _stock_reader(business_id: int = Path(ge=1), db: Session = Depends(get_db)) -> int:
    """Ombor ko'ra oladigan yoki shu muassasaning faol xodimi (o'z qoldig'i uchun); Ombor moduli yoqilgan bo'lishi shart."""
    ok = db.scalar(text("""
        SELECT app.has_perm(:b, 'inventory.view')
            OR (app.my_member_in(:b) IS NOT NULL AND app.module_enabled(:b, 'inventory') AND app.business_operational(:b))
    """), {"b": business_id})
    if not ok:
        raise HTTPException(403, detail={"code": "forbidden", "message": "Bu amal uchun huquq yo'q"})
    return business_id


# Ko'rinishlar (sql/075): huquq filtri ichida, kam qoldi = berilganining 20% i yoki undan kami
_STAFF_SELECT = """
    SELECT s.member_id, s.member_name, s.member_title, s.product_id, s.product_name, s.unit,
           s.issued, s.used, s.returned, s.qty, s.is_low, s.updated_at
      FROM staff_stock_view s
"""


@router.get("/staff-stock", response_model=list[StaffStockOut])
def staff_stock(member_id: int | None = Query(default=None, ge=1), product_id: int | None = Query(default=None, ge=1),
                mine: bool = False, low: bool = False, business_id: int = Depends(_stock_reader),
                db: Session = Depends(get_db)):
    """Xodimlardagi qoldiq. mine=true — faqat o'zimniki (xodim kabineti)."""
    rows = db.execute(text(f"""{_STAFF_SELECT}
         WHERE s.business_id = :b
           AND (s.issued > 0)
           AND (CAST(:m AS bigint) IS NULL OR s.member_id = :m)
           AND (CAST(:p AS bigint) IS NULL OR s.product_id = :p)
           AND (NOT :mine OR s.member_id = app.my_member_in(:b))
           AND (NOT :low OR (s.issued > 0 AND s.qty <= s.issued * 0.2))
         ORDER BY s.member_name, s.product_name
    """), {"b": business_id, "m": member_id, "p": product_id, "mine": mine, "low": low}).mappings()
    return [StaffStockOut(**r) for r in rows]


@router.get("/staff-stock/moves", response_model=list[StaffStockMoveOut])
def staff_stock_moves(member_id: int | None = Query(default=None, ge=1), product_id: int | None = Query(default=None, ge=1),
                      mine: bool = False, limit: int = Query(default=50, ge=1, le=200),
                      business_id: int = Depends(_stock_reader), db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT x.id, x.member_id, x.member_name, x.product_id, x.product_name, x.unit,
               x.kind, x.qty, x.note, x.created_by_name, x.created_at
          FROM staff_stock_moves_view x
         WHERE x.business_id = :b
           AND (CAST(:m AS bigint) IS NULL OR x.member_id = :m)
           AND (CAST(:p AS bigint) IS NULL OR x.product_id = :p)
           AND (NOT :mine OR x.member_id = app.my_member_in(:b))
         ORDER BY x.created_at DESC, x.id DESC
         LIMIT :limit
    """), {"b": business_id, "m": member_id, "p": product_id, "mine": mine, "limit": limit}).mappings()
    return [StaffStockMoveOut(**r) for r in rows]


@router.get("/staff-stock/members")
def staff_stock_members(business_id: int = Depends(_manage), db: Session = Depends(get_db)) -> list[dict]:
    """Tovar berish oynasi uchun: muassasaning faol xodimlari (ombor boshqaruvchisiga)."""
    rows = db.execute(text("""
        SELECT m.id, u.full_name, m.title, m.role::text AS role
          FROM business_members m JOIN users u ON u.id = m.user_id
         WHERE m.business_id = :b AND m.is_active
         ORDER BY (m.role = 'staff') DESC, u.full_name
    """), {"b": business_id}).mappings()
    return [dict(r) for r in rows]


@router.post("/staff-stock", response_model=StaffStockOut, status_code=201)
def staff_stock_move(body: StaffStockIn, business_id: int = Depends(_stock_reader), db: Session = Depends(get_db)):
    """Berish / sarf / qaytarish. Sarfda member_id berilmasa — o'zim."""
    member = body.member_id or db.scalar(text("SELECT app.my_member_in(:b)"), {"b": business_id})
    if member is None:
        raise HTTPException(422, detail={"code": "member_required", "message": "Xodimni tanlang"})
    if body.kind != "usage" and body.member_id is None:
        raise HTTPException(422, detail={"code": "member_required", "message": "Xodimni tanlang"})
    db.execute(text("SELECT app.staff_stock_move(:b, :m, :p, :k, :q, :n)"),
               {"b": business_id, "m": member, "p": body.product_id, "k": body.kind, "q": body.qty, "n": body.note})
    db.commit()
    row = db.execute(text(f"{_STAFF_SELECT} WHERE s.member_id = :m AND s.product_id = :p"),
                     {"m": member, "p": body.product_id}).mappings().first()
    return StaffStockOut(**row)
