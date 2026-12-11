import datetime as dt
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


class BookingCreate(BaseModel):
    member_id: int | None = Field(default=None, ge=1)    # yakka rejimda shart emas — direktorga yoziladi (062)
    service_id: int = Field(ge=1)
    starts_at: AwareDatetime
    note: str | None = Field(default=None, max_length=500)
    promo_code: str | None = Field(default=None, max_length=20)


class QuoteIn(BaseModel):
    member_id: int | None = Field(default=None, ge=1)
    service_id: int = Field(ge=1)
    starts_at: AwareDatetime
    promo_code: str | None = Field(default=None, max_length=20)


class QuoteOut(BaseModel):
    price: int
    percent: int
    discount: int
    final: int
    source: Literal["hot", "promo", "loyalty"] | None
    code_error: Literal["promo_not_found", "promo_used", "promo_limit", "promo_first_visit"] | None


class CancelIn(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class RescheduleIn(BaseModel):
    starts_at: AwareDatetime


class ArrivedIn(BaseModel):
    arrived: bool = True                                # false — xato bosilgan belgini olib tashlash


class CancelReasonIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    sort_order: int = Field(default=0, ge=0, le=999)


class CancelReasonOut(BaseModel):
    id: int
    name: str
    sort_order: int


class StatusIn(BaseModel):
    status: Literal["confirmed", "in_progress", "completed", "no_show"]


class DeviceIn(BaseModel):
    token: str = Field(pattern=r"^ExponentPushToken\[[A-Za-z0-9_-]+\]$", max_length=200)
    platform: Literal["ios", "android"]


class ClientContactOut(BaseModel):
    phone: str
    tel_url: str


class NotificationOut(BaseModel):
    id: int
    type: str
    title: str
    body: str | None
    data: dict | None
    read_at: dt.datetime | None
    created_at: dt.datetime


class AppointmentOut(BaseModel):
    id: int
    business_id: int
    business_name: str | None
    business_slug: str | None = None
    business_address: str | None = None
    business_lat: float | None = None
    business_lng: float | None = None
    member_id: int
    member_name: str | None
    status: str
    starts_at: dt.datetime
    ends_at: dt.datetime
    total_price: int
    discount: int = 0                                   # aksiya chegirmasi (so'm); to'lanadigani total_price - discount
    discount_source: Literal["hot", "promo", "loyalty"] | None = None
    services: list[str]
    services_ru: list[str] = []                         # ruscha nomlar (yo'q bo'lsa o'zbekchasi) — ruscha ilova/panel uchun
    service_ids: list[int]
    client_note: str | None
    cancel_reason: str | None
    arrived_at: dt.datetime | None = None               # "Mijoz keldi" belgisi (qabulxona yoki usta bosgan vaqt)
    payment_confirmed_at: dt.datetime | None = None     # "To'lov qabul qilindi" (sql/080) — hisobot/oylikka shundan keyin
    processing_offset_min: int = 0                      # kutish oynasi boshlanishi (bron boshidan, daqiqa)
    processing_min: int = 0                             # kutish davomiyligi: usta bo'sh, boshqa mijozni olishi mumkin
    buffer_min: int = 0                                 # tugagandan keyin usta band (tozalash)
    attendance: Literal["reminded", "confirmed", "no_response"] | None = None
    needs_contact: bool = False                         # ochiq ogohlantirish: qo'ng'iroq tugmasi faol
    review_rating: int | None = None                    # mijoz qo'ygan baho (bo'lsa)
    review_staff_rating: int | None = None
    can_review: bool = False                            # yakunlangan, 30 kun o'tmagan, hali baholanmagan
    confirm_by: dt.datetime | None = None               # 'pending': salon shu vaqtgacha tasdiqlamasa — avtomatik bekor
    client_name: str | None = None                      # faqat 'clients.view' huquqi borlarga
    client_phone: str | None = None
    client_alert: str | None = None                     # jamoa uchun ogohlantirish (mijozlar bazasi yoki shu bron ustasi)
    client_allergies: str | None = None
    client_medical: list[str] = []                      # anketadagi tibbiy ogohlantirishlar (058)
    client_backup_phone: str | None = None              # mijozning zaxira raqami (faqat 'clients.view')
    resource_id: int | None = None                      # xona / kreslo / apparat (059)
    resource_name: str | None = None
