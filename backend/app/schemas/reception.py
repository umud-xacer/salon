import datetime as dt

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.core.security import normalize_phone
from app.schemas.appointments import AppointmentOut
from app.schemas.blocks import CalendarBlock


class CalendarStaff(BaseModel):
    id: int
    full_name: str
    title: str | None


class CalendarResource(BaseModel):
    id: int
    name: str
    kind: str
    capacity: int
    status: str


class CalendarOut(BaseModel):
    start: dt.date
    days: int
    hour_from: int
    hour_to: int
    staff: list[CalendarStaff]
    appointments: list[AppointmentOut]
    blocks: list[CalendarBlock] = []          # tushlik, tozalash, ta'til — band oraliqlar
    resources: list["CalendarResource"] = []  # xona/kreslo ko'rinishi uchun (059)


class OptionService(BaseModel):
    id: int
    name: str
    duration_min: int
    price: int


class OptionStaff(CalendarStaff):
    service_ids: list[int]
    prices: dict[int, int] = {}              # shu xodimning o'z narxi bor xizmatlari


class ReceptionOptions(BaseModel):
    services: list[OptionService]
    staff: list[OptionStaff]


class AnySlot(BaseModel):
    starts_at: dt.datetime
    ends_at: dt.datetime
    time: str
    free_staff: int


class ReceptionBooking(BaseModel):
    member_id: int | None = Field(default=None, ge=1)     # None = istalgan usta
    service_id: int = Field(ge=1)
    starts_at: AwareDatetime
    client_name: str = Field(min_length=2, max_length=120)
    client_phone: str | None = None                     # ko'chadan kelgan mijoz telefonini aytmasligi mumkin
    note: str | None = Field(default=None, max_length=500)
    resource_id: int | None = Field(default=None, ge=1)   # qo'lda tanlangan xona/kreslo (bo'lmasa — avtomatik)

    @field_validator("client_phone")
    @classmethod
    def _norm(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v and v.strip() else None

    @field_validator("client_name")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 2:
            raise ValueError("Mijoz ismi juda qisqa")
        return v


class MyClientOut(BaseModel):
    """Xodimning o'z mijozi ("Mijozlarim")."""
    client_id: int
    full_name: str
    phone: str | None
    visits: int                      # yakunlangan tashriflar
    last_visit: dt.datetime | None
    next_visit: dt.datetime | None


class PriceGridService(BaseModel):
    """Narxlar setkasi: xizmat (umumiy narx va vaqt)."""
    id: int
    name: str
    name_ru: str | None
    category: str | None
    category_ru: str | None
    duration_min: int
    price: int


class PriceGridCell(BaseModel):
    """Ustaga xos narx/vaqt (ustaga biriktirilgan xizmat). custom_* — direktor ustaga alohida qo'ygan qiymat."""
    member_id: int
    service_id: int
    price: int
    duration_min: int
    custom_price: bool
    custom_duration: bool


class PriceGridOut(BaseModel):
    services: list[PriceGridService]
    staff: list[CalendarStaff]
    cells: list[PriceGridCell]
