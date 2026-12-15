from datetime import datetime, time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator

from app.core.security import normalize_phone

Price = Field(ge=0, le=100_000_000)            # so'm
Duration = Field(ge=5, le=720)                 # daqiqa


def _https(v: HttpUrl | None) -> str | None:
    if v is None:
        return None
    if v.scheme != "https":
        raise ValueError("Faqat https:// havola")
    return str(v)


# ─── Ochiq katalog ──────────────────────────────────────────────────────────
class CityOut(BaseModel):
    """Qidiruvdagi joylashuv tanlovi: muassasasi bor shahar (markazidan 50 km — "Butun shahar bo'yicha" bilan bir xil)."""
    slug: str
    name_uz: str
    name_ru: str
    lat: float
    lng: float
    count: int


class CategoryOut(BaseModel):
    id: int
    slug: str
    name_uz: str
    name_ru: str
    icon: str | None
    kind: str = "salon"              # salon | pharmacy | clinic — ilova sahifasi shunga qarab


class PublicProduct(BaseModel):
    id: int
    name: str
    category: str | None
    unit: str
    price: int
    stock: Literal["in", "low", "out"]


class ProductCategory(BaseModel):
    category: str
    count: int


class PublicProducts(BaseModel):
    items: list[PublicProduct]
    categories: list[ProductCategory]


class BusinessCard(BaseModel):
    """Ro'yxat va xarita belgisi uchun qisqa ma'lumot."""
    id: int
    slug: str
    name: str
    category: str
    category_name: str
    category_name_ru: str | None = None   # ruscha ilova uchun
    city: str | None
    address: str | None
    lat: float
    lng: float
    distance_m: int | None = None
    rating_avg: float
    rating_count: int
    logo_url: str | None
    min_price: int | None
    top_service: str | None = None
    photos: list[str] = []
    is_open_now: bool
    # Tarmoq: filial yorlig'i, asosiy kompaniya nomi (filial bo'lsa), ilovadagi filiallar soni (o'zi bilan)
    branch_name: str | None = None
    chain_name: str | None = None
    branch_count: int = 1
    promo_percent: int | None = None      # xarita: bugungi eng katta aksiya (Hot Slots yoki ochiq promokod), %
    map_image: str | None = None          # xarita belgisi: logo yoki birinchi rasmning 128px nusxasi


class NearbyOut(BaseModel):
    items: list[BusinessCard]
    total: int
    radius_m: int


class HoursOut(BaseModel):
    weekday: int
    opens_at: time
    closes_at: time


class ServiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    name_ru: str | None = None          # ixtiyoriy ruscha nom (ilova va panel ruscha tilda)
    description: str | None
    duration_min: int
    price: int


class ServiceGroupOut(BaseModel):
    category_id: int | None
    category_name: str
    category_name_ru: str | None = None
    services: list[ServiceOut]


class StaffOut(BaseModel):
    member_id: int
    full_name: str
    title: str | None
    bio: str | None
    photo_url: str | None
    rating_avg: float
    rating_count: int
    service_ids: list[int]


class BranchOut(BaseModel):
    """Tarmoqdagi boshqa filial (salon sahifasida "Boshqa filiallar")."""
    id: int
    slug: str
    name: str
    branch_name: str | None
    city: str | None
    address: str | None
    lat: float
    lng: float
    rating_avg: float
    rating_count: int
    is_open_now: bool


class BusinessDetail(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None
    category: str
    category_name: str
    category_name_ru: str | None = None
    kind: str = "salon"
    phone: str | None
    city: str | None
    address: str | None
    lat: float | None
    lng: float | None
    logo_url: str | None
    cover_url: str | None
    rating_avg: float
    rating_count: int
    is_open_now: bool
    hours: list[HoursOut]
    photos: list[str]
    service_groups: list[ServiceGroupOut]
    staff: list[StaffOut]
    solo: bool = False                       # yakka rejim: "Usta tanlang" qadami ko'rsatilmaydi (062)
    branch_name: str | None = None
    chain_name: str | None = None
    branch_count: int = 1
    branches: list[BranchOut] = []


class RegionOut(BaseModel):
    name: str
    districts: list[str]


class ReverseAddressOut(BaseModel):
    address: str
    region: str | None
    district: str | None
    display: str


class PlaceOut(BaseModel):
    address: str
    name: str
    lat: float
    lng: float
    precision: str


# ─── Salon egasi: profil ────────────────────────────────────────────────────
class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=3000)
    phone: str | None = None
    region: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=37, le=46)      # O'zbekiston hududi (sql/076)
    lng: float | None = Field(default=None, ge=55, le=74)
    is_listed: bool | None = None
    logo_url: HttpUrl | None = None
    cover_url: HttpUrl | None = None
    branch_name: str | None = Field(default=None, max_length=80)   # filial yorlig'i ("Chilonzor filiali")

    @field_validator("branch_name")
    @classmethod
    def _branch(cls, v):
        return v.strip() or None if v else None

    @field_validator("phone")
    @classmethod
    def norm_phone(cls, v):
        return normalize_phone(v) if v else v

    @field_validator("logo_url", "cover_url")
    @classmethod
    def https_only(cls, v):
        return _https(v)

    @model_validator(mode="after")
    def _both_coords(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("lat va lng birga yuborilishi kerak")
        return self


class LocationRequestOut(BaseModel):
    """Direktor saqlagan joy: 'pending' — Super Admin tasdig'ini kutyapti, 'rejected' — qaytarilgan."""
    id: int
    status: Literal["pending", "rejected"]
    region: str | None
    city: str | None
    address: str | None
    lat: float | None
    lng: float | None
    moved_m: int | None = None
    submitted_at: datetime
    reject_reason: str | None = None


class LocationRejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class ProfileOut(BaseModel):
    id: int
    slug: str
    name: str
    description: str | None
    category_id: int
    status: str
    phone: str | None
    region: str | None = None
    city: str | None                 # manzil va lat/lng — tasdiqlangan (ilovada ko'rinadigan) joy
    address: str | None
    lat: float | None
    lng: float | None
    location_request: LocationRequestOut | None = None
    is_listed: bool
    logo_url: str | None
    cover_url: str | None
    category_name: str
    branch_name: str | None = None   # filial yorlig'i
    parent_name: str | None = None   # filial bo'lsa — asosiy kompaniya nomi (faqat ko'rish uchun)
    default_opens_at: time           # muassasa turining standart ish vaqti
    default_closes_at: time
    is_solo_mode: bool = False       # yakka (direktor — yagona mutaxassis) yoki jamoa (062)


class HoursIn(BaseModel):
    weekday: int = Field(ge=1, le=7)
    opens_at: time
    closes_at: time

    @model_validator(mode="after")
    def _order(self):
        if self.closes_at <= self.opens_at:
            raise ValueError("Yopilish vaqti ochilishdan keyin bo'lishi kerak")
        return self


class HoursReplace(BaseModel):
    days: list[HoursIn] = Field(max_length=7)          # ro'yxatda yo'q kun — dam olish kuni

    @field_validator("days")
    @classmethod
    def _unique(cls, v):
        if len({d.weekday for d in v}) != len(v):
            raise ValueError("Bir kun ikki marta berilgan")
        return v


class PhotoIn(BaseModel):
    url: HttpUrl
    sort_order: int = Field(default=0, ge=0, le=100)

    @field_validator("url")
    @classmethod
    def https_only(cls, v):
        return _https(v)


class PhotoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    url: str
    sort_order: int


# ─── Salon egasi: xizmatlar ─────────────────────────────────────────────────
class ServiceCategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    name_ru: str | None = Field(default=None, max_length=80)
    sort_order: int | None = Field(default=None, ge=0, le=1000)     # bo'sh — oxiriga qo'shiladi

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = " ".join(v.split())
        if not v:
            raise ValueError("Bo'lim nomi bo'sh")
        return v


class ServiceCategoryUpdate(BaseModel):
    """Qisman o'zgartirish: faqat nom yoki faqat tartib (nom o'zgarganda tartib 0 ga tushib ketmaydi)."""
    name: str | None = Field(default=None, min_length=1, max_length=80)
    name_ru: str | None = Field(default=None, max_length=80)      # "" — ruscha nomni o'chirish
    sort_order: int | None = Field(default=None, ge=0, le=1000)

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = " ".join(v.split())
        if not v:
            raise ValueError("Bo'lim nomi bo'sh")
        return v


class ServiceCategoryOrder(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=200)


class ServiceCategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    name_ru: str | None = None
    sort_order: int
    service_count: int = 0


class ServiceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    name_ru: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = Field(default=None, ge=1)
    duration_min: int = Duration
    price: int = Price
    # Qo'shimcha vaqt (051): kutish — xizmat ichida, usta bo'sh; bufer — xizmatdan keyin, usta band
    processing_offset_min: int = Field(default=0, ge=0, le=715)
    processing_min: int = Field(default=0, ge=0, le=710)
    buffer_min: int = Field(default=0, ge=0, le=120)

    @field_validator("name_ru", mode="before")
    @classmethod
    def _ru(cls, v):
        if isinstance(v, str):
            v = " ".join(v.split())
            return v or None
        return v


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    name_ru: str | None = Field(default=None, min_length=2, max_length=120)   # "" — o'chirish
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = Field(default=None, ge=1)
    duration_min: int | None = Field(default=None, ge=5, le=720)
    price: int | None = Field(default=None, ge=0, le=100_000_000)
    is_active: bool | None = None
    # Qo'shimcha vaqt (051): kutish — xizmat ichida, usta bo'sh; bufer — xizmatdan keyin, usta band
    processing_offset_min: int | None = Field(default=None, ge=0, le=715)
    processing_min: int | None = Field(default=None, ge=0, le=710)
    buffer_min: int | None = Field(default=None, ge=0, le=120)

    @field_validator("name_ru", mode="before")
    @classmethod
    def _ru(cls, v):
        if isinstance(v, str):
            v = " ".join(v.split())
            return v or None
        return v


class ServiceAdminOut(ServiceOut):
    category_id: int | None
    is_active: bool
    processing_offset_min: int = 0
    processing_min: int = 0
    buffer_min: int = 0


# ─── Muassasa turlari (Super Admin) ─────────────────────────────────────────
class ServicePreset(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    duration_min: int = Field(ge=5, le=720)
    price: int = Field(ge=0, le=100_000_000)
    category: str | None = Field(default=None, max_length=80)    # bo'lim: "Ortodontiya (breketlar)"
    name_ru: str | None = Field(default=None, max_length=120)    # ruscha nom (sql/036)
    category_ru: str | None = Field(default=None, max_length=80)

    @field_validator("name")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("category")
    @classmethod
    def _strip_category(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


class BusinessTypeIn(BaseModel):
    kind: Literal["salon", "pharmacy", "clinic"] = "salon"
    name_uz: str = Field(min_length=2, max_length=80)
    name_ru: str = Field(min_length=2, max_length=80)
    icon: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9-]+$")
    sort_order: int = Field(default=0, ge=0, le=1000)
    is_active: bool = True
    opens_at: time = time(9)
    closes_at: time = time(20)
    service_presets: list[ServicePreset] = Field(default_factory=list, max_length=50)
    staff_titles: list[str] = Field(default_factory=list, max_length=30)
    staff_word: str | None = Field(default=None, max_length=40)           # "Mutaxassis"; bo'sh — standart

    @field_validator("staff_word")
    @classmethod
    def _word(cls, v: str | None) -> str | None:
        v = " ".join((v or "").split())
        if v and len(v) < 2:
            raise ValueError("Xodim nomi kamida 2 harf")
        return v or None

    @field_validator("staff_titles")
    @classmethod
    def _titles(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for t in v:
            t = t.strip()
            if len(t) > 80:
                raise ValueError("Lavozim nomi 80 belgidan oshmasin")
            if t and t.lower() not in {x.lower() for x in out}:
                out.append(t)
        return out

    @model_validator(mode="after")
    def _check(self):
        if self.closes_at <= self.opens_at:
            raise ValueError("Yopilish vaqti ochilishdan keyin bo'lishi kerak")
        names = [p.name.lower() for p in self.service_presets]
        if len(set(names)) != len(names):
            raise ValueError("Tavsiya xizmatlar nomi takrorlanmasin")
        return self


class BusinessTypeCreate(BusinessTypeIn):
    slug: str = Field(pattern=r"^[a-z0-9]+(_[a-z0-9]+)*$", max_length=40)


class BusinessTypeUpdate(BaseModel):
    kind: Literal["salon", "pharmacy", "clinic"] | None = None
    name_uz: str | None = Field(default=None, min_length=2, max_length=80)
    name_ru: str | None = Field(default=None, min_length=2, max_length=80)
    icon: str | None = Field(default=None, max_length=40, pattern=r"^[a-z0-9-]+$")
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None
    opens_at: time | None = None
    closes_at: time | None = None
    service_presets: list[ServicePreset] | None = Field(default=None, max_length=50)
    staff_titles: list[str] | None = Field(default=None, max_length=30)
    staff_word: str | None = Field(default=None, max_length=40)


class BusinessTypeOut(BusinessTypeCreate):
    id: int
    business_count: int


# ─── Salon egasi: tavsiya xizmatlar ─────────────────────────────────────────
class PresetOut(ServicePreset):
    exists: bool                                    # salonda shu nomli xizmat bor


class PresetsOut(BaseModel):
    category_name: str
    category_name_ru: str | None = None
    presets: list[PresetOut]


class PresetsApply(BaseModel):
    names: list[str] = Field(min_length=1, max_length=50)


class MemberServiceIn(BaseModel):
    service_id: int = Field(ge=1)
    custom_price: int | None = Field(default=None, ge=0, le=100_000_000)
    custom_duration: int | None = Field(default=None, ge=5, le=720)


class MemberServicesReplace(BaseModel):
    services: list[MemberServiceIn] = Field(max_length=200)

    @field_validator("services")
    @classmethod
    def _unique(cls, v):
        if len({s.service_id for s in v}) != len(v):
            raise ValueError("Xizmat ikki marta berilgan")
        return v


class MyServiceOut(BaseModel):
    service_id: int
    name: str
    duration_min: int                      # xizmatning umumiy davomiyligi
    custom_duration: int | None            # menga xos (bo'lmasa — umumiy)
    price: int


class MyDurationIn(BaseModel):
    custom_duration: int | None = Field(default=None, ge=5, le=720, multiple_of=5)
