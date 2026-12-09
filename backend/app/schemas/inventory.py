from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

MAX_MONEY = 1_000_000_000_000
MAX_QTY = Decimal("999999999")

Qty = Field(gt=0, le=MAX_QTY, decimal_places=3)


class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    sku: str | None = Field(default=None, max_length=60)
    category: str | None = Field(default=None, max_length=80)
    barcode: str | None = Field(default=None, pattern=r"^[0-9A-Za-z-]{4,64}$")
    unit: str = Field(default="dona", min_length=1, max_length=20)
    cost_price: int = Field(default=0, ge=0, le=MAX_MONEY)
    sale_price: int = Field(default=0, ge=0, le=MAX_MONEY)
    min_qty: Decimal = Field(default=Decimal(0), ge=0, le=MAX_QTY, decimal_places=3)


class ProductCreate(ProductIn):
    """Yangi mahsulot. initial_qty > 0 bo'lsa, shu so'rovning o'zida kirim yoziladi (skanerdan tezkor qo'shish)."""
    initial_qty: Decimal = Field(default=Decimal(0), ge=0, le=MAX_QTY, decimal_places=3)


class BulkProductsIn(BaseModel):
    """Ommaviy qo'shish (jadval, CSV/Excel, tayyor ro'yxat). Qatorlar alohida tekshiriladi: xato qator
    butun so'rovni rad etmaydi — javobda qaysi qator nima uchun o'tmagani qaytadi (InvenTree importeri kabi)."""
    items: list[dict] = Field(min_length=1, max_length=500)


class BulkRowResult(BaseModel):
    row: int                                   # so'rovdagi tartib raqami (0 dan)
    status: Literal["created", "duplicate", "invalid"]
    product_id: int | None = None
    message: str | None = None


class BulkProductsOut(BaseModel):
    created: int
    duplicates: int
    invalid: int
    rows: list[BulkRowResult]


class BarcodeSuggestion(BaseModel):
    name: str
    unit: str | None = None
    category: str | None = None
    source: str                 # own | community | openbeautyfacts | openfoodfacts | openproductsfacts | upcitemdb


class BarcodeLookupOut(BaseModel):
    """Skaner natijasi: omborda bor mahsulot (product) yoki yangi mahsulot uchun nom taklifi (suggestion) yoki hech narsa."""
    product: "ProductOut | None" = None
    suggestion: BarcodeSuggestion | None = None


class ProductTemplateOut(BaseModel):
    name: str
    category: str
    unit: str
    min_qty: int
    exists: bool                               # bu nomdagi mahsulot omborda allaqachon bor


class ProductUpdate(ProductIn):
    is_active: bool = True


class ProductOut(BaseModel):
    id: int
    name: str
    sku: str | None
    category: str | None = None
    barcode: str | None = None
    unit: str
    cost_price: int
    sale_price: int
    min_qty: float
    current_qty: float
    is_active: bool
    is_low: bool


class InventorySummary(BaseModel):
    products: int
    low_count: int
    stock_value: int
    low: list[ProductOut]


class MovementIn(BaseModel):
    type: Literal["purchase", "usage", "write_off"]
    qty: Decimal = Qty
    unit_cost: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    note: str | None = Field(default=None, max_length=500)


class CountIn(BaseModel):
    """Sanoq: joyida sanalgan haqiqiy qoldiq. Farqni server hisoblaydi."""
    counted: Decimal = Field(ge=0, le=MAX_QTY, decimal_places=3)
    note: str = Field(min_length=3, max_length=500)


class MovementOut(BaseModel):
    id: int
    product_id: int
    product_name: str
    unit: str
    type: str
    qty: float
    unit_cost: int | None
    note: str | None
    created_by_name: str | None
    created_at: datetime


# ─── Xodimlarga taqsimlash (sql/075) ─────────────────────────────────────────
class StaffStockIn(BaseModel):
    """issue — ombordan xodimga berish; usage — xodim sarfladi; return — omborga qaytardi.
    member_id: berish/qaytarishda majburiy; sarfda bo'sh — o'zim (xodim)."""
    kind: Literal["issue", "usage", "return"]
    product_id: int = Field(ge=1)
    member_id: int | None = Field(default=None, ge=1)
    qty: Decimal = Qty
    note: str | None = Field(default=None, max_length=500)


class StaffStockOut(BaseModel):
    member_id: int
    member_name: str
    member_title: str | None
    product_id: int
    product_name: str
    unit: str
    issued: float
    used: float
    returned: float
    qty: float
    is_low: bool
    updated_at: datetime


class StaffStockMoveOut(BaseModel):
    id: int
    member_id: int
    member_name: str
    product_id: int
    product_name: str
    unit: str
    kind: str
    qty: float
    note: str | None
    created_by_name: str | None
    created_at: datetime


BarcodeLookupOut.model_rebuild()      # ProductOut pastroqda e'lon qilingan
