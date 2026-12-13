from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.security import normalize_phone, validate_password_strength
from app.schemas.catalog import LocationRequestOut
from app.services.uz_regions import REGION_NAMES


class _Phone(BaseModel):
    phone: str

    @field_validator("phone")
    @classmethod
    def _norm(cls, v: str) -> str:
        return normalize_phone(v)


# ─── Auth ───────────────────────────────────────────────────────────────────
class OtpRequest(_Phone):
    pass


class OtpRequestOut(BaseModel):
    sent: bool = True
    expires_in: int
    channel: Literal["sms", "telegram"] = "sms"   # kod qayerga yuborildi (ilova yozuvi shunga qarab)
    dev_code: str | None = None            # faqat dev/test muhitida


Gender = Literal["male", "female"]


def _past_date(value: date | None) -> date | None:
    if value is not None and not date(1900, 1, 1) <= value <= date.today():
        raise ValueError("Tug'ilgan sana noto'g'ri")
    return value


class OtpVerify(_Phone):
    """Yangi foydalanuvchi uchun qolgan maydonlar saqlanadi, mavjud hisob o'zgarmaydi."""
    code: str = Field(pattern=r"^\d{6}$")
    full_name: str | None = Field(default=None, max_length=120)
    birth_date: date | None = None
    gender: Gender | None = None
    password: str | None = Field(default=None, max_length=128)
    link_token: str | None = Field(default=None, max_length=2000)   # Google hisobini shu raqamga bog'lash

    @field_validator("birth_date")
    @classmethod
    def _birth(cls, v: date | None) -> date | None:
        return _past_date(v)

    @field_validator("password")
    @classmethod
    def _password(cls, v: str | None) -> str | None:
        if v is not None:
            validate_password_strength(v)
        return v


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    birth_date: date | None = None
    gender: Gender | None = None
    language: Literal["uz", "ru", "en"] | None = None
    backup_phone: str | None = None                     # "" yoki null — o'chirish

    @field_validator("backup_phone")
    @classmethod
    def _backup(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v and v.strip() else None

    @field_validator("birth_date")
    @classmethod
    def _birth(cls, v: date | None) -> date | None:
        return _past_date(v)


class PhoneConfirm(BaseModel):
    """Bron oldidan: asosiy raqam hamon to'g'ri; xohlasa zaxira raqamni ham yangilaydi."""
    backup_phone: str | None = None

    @field_validator("backup_phone")
    @classmethod
    def _backup(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v and v.strip() else None


class PasswordForgot(_Phone):
    pass


class PasswordReset(_Phone):
    code: str = Field(pattern=r"^\d{6}$")
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v: str) -> str:
        validate_password_strength(v)
        return v


class PasswordLogin(_Phone):
    password: str = Field(min_length=1, max_length=128)
    link_token: str | None = Field(default=None, max_length=2000)   # Google hisobini shu kirishda bog'lash


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)


class SetPasswordIn(BaseModel):
    old_password: str | None = Field(default=None, max_length=128)
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v: str) -> str:
        validate_password_strength(v)
        return v


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone: str
    full_name: str
    birth_date: date | None = None
    gender: str | None = None
    language: str
    is_superadmin: bool
    must_change_password: bool
    backup_phone: str | None = None                     # zaxira aloqa raqami
    phone_confirmed_at: datetime | None = None          # oxirgi marta "raqamim hamon shu" deb tasdiqlagan


class LoginOut(TokenOut):
    user: UserOut
    is_new: bool = False


class TwoFactorOut(BaseModel):
    """Super Admin: parol to'g'ri, kod Telegramga yuborildi — token /auth/2fa/verify dan keyin."""
    need_2fa: bool = True
    challenge: str
    expires_in: int
    resend_in: int
    # Kod qaysi Telegramga borishi mumkin (yashirilgan raqamlar). Bir nechta bo'lsa sent=false — avval tanlanadi
    targets: list[str] = []
    sent: bool = True


class TwoFactorVerifyIn(BaseModel):
    challenge: str = Field(min_length=16, max_length=64)
    code: str = Field(pattern=r"^\d{6}$")


class TwoFactorResendIn(BaseModel):
    challenge: str = Field(min_length=16, max_length=64)
    target: int | None = Field(default=None, ge=0, le=9)      # TwoFactorOut.targets indeksi


class TelegramStartIn(BaseModel):
    link_token: str | None = Field(default=None, max_length=2000)


class TelegramStartOut(BaseModel):
    nonce: str
    url: str                                   # https://t.me/<bot>?start=<nonce>
    expires_in: int


class TelegramPollIn(BaseModel):
    nonce: str = Field(min_length=16, max_length=64)
    panel: bool = False          # biznes paneli: yangi mijoz yaratilmaydi, faqat direktor/xodim kiradi


class TelegramPollOut(BaseModel):
    status: Literal["pending", "ok"]
    login: LoginOut | None = None


class GoogleLoginIn(BaseModel):
    id_token: str = Field(min_length=20, max_length=4096)
    panel: bool = False          # biznes paneli: hisob biznesga ulanmagan bo'lsa — not_linked


class GoogleLoginOut(BaseModel):
    """need_phone — Google hisobi hali hech kimga bog'lanmagan: raqam bir marta tasdiqlanadi (link_token bilan)."""
    need_phone: bool = False
    link_token: str | None = None
    login: LoginOut | None = None


class MembershipOut(BaseModel):
    member_id: int
    business_id: int
    business_name: str
    business_slug: str = ""                               # panel manzili: /barber-lab/kassa
    business_kind: str = "salon"                          # salon | pharmacy | clinic — panel yozuvlari
    staff_titles: list[str] = []                          # turga mos lavozim/mutaxassislik tavsiyalari
    business_type_name: str | None = None                 # "Stomatologiya", "Sartaroshxona" — panel bo'lim nomi
    business_type_name_ru: str | None = None              # ruscha panel uchun ("Стоматология")
    staff_word: str | None = None                         # turning xodim nomi ("Mutaxassis"), yo'q bo'lsa — standart
    business_status: str
    business_active: bool                                 # obuna bayrog'i
    subscription_ends_at: datetime | None                 # None = muddatsiz
    operational: bool                                     # False: salon to'xtatilgan, ma'lumot saqlanadi
    role: str
    panel: Literal["admin", "staff"]                      # egasi/menejer/kassir yoki usta
    title: str | None
    permissions: list[str]
    modules: list[str]
    # Tarmoq: chain_id — asosiy kompaniya id si; panelda bir tarmoq filiallari orasida almashtirgich shu bo'yicha
    parent_id: int | None = None
    chain_id: int | None = None
    chain_name: str | None = None
    branch_name: str | None = None
    # Qabulxona rejimi: faol Administrator bor bo'lsa oddiy xodim bron/to'lov qila olmaydi
    has_reception: bool = False


class MeOut(BaseModel):
    user: UserOut
    # Mobil ilova qaysi oynani ochishini shu maydon hal qiladi
    workspace: Literal["superadmin", "business", "client"]
    memberships: list[MembershipOut]


# ─── Super Admin ────────────────────────────────────────────────────────────
def _known_region(value: str | None) -> str | None:
    if value is not None and value not in REGION_NAMES:
        raise ValueError("Viloyat ro'yxatda yo'q")
    return value


RESERVED_SLUGS = {"superadmin", "b", "api", "assets", "media", "login", "admin", "panel", "health", "static"}


class BusinessCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=140)
    category_id: int = Field(ge=1)
    region: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    # Lokatsiyasiz salon mijoz ilovasida ko'rinmaydi, shuning uchun yaratishda majburiy
    # Faqat O'zbekiston hududi (bazada ham CHECK, sql/076): (0,0) yoki almashgan lat/lng yo'nalishni buzadi
    lat: float = Field(ge=37, le=46)
    lng: float = Field(ge=55, le=74)
    # Filial bo'lsa direktor maydonlari bo'sh qoldiriladi — asosiy kompaniyaning direktori biriktiriladi
    owner_phone: str | None = None
    owner_full_name: str | None = Field(default=None, min_length=2, max_length=120)
    owner_password: str | None = Field(default=None, max_length=128)   # direktorning boshlang'ich paroli
    parent_id: int | None = Field(default=None, ge=1)                    # asosiy kompaniya (filial yaratilsa)
    branch_name: str | None = Field(default=None, max_length=80)         # "Chilonzor filiali"
    # Barcha yo'nalishlarda bir xil asosiy to'plam (o'zi ro'yxatdan o'tganda ham shu, sql/070)
    modules: list[str] = ["booking", "finance", "inventory", "payroll", "reviews"]
    subscription_days: int | None = Field(default=None, ge=1, le=3660)    # None = muddatsiz
    # activation — 1-sanagacha kunbay qarz, muhlat tugaguncha to'lanadi (sql/043); None — subscription_days bo'yicha
    billing_mode: Literal["activation", "trial", "unlimited"] | None = None
    # Ishlash formati (062): solo — direktor o'zi yagona mutaxassis; team — xodimlar bilan. Filial — doim team
    work_mode: Literal["solo", "team"] = "team"
    plan_id: int | None = Field(default=None, ge=1)      # None = birinchi faol tarif (odatda Start)

    @field_validator("owner_phone")
    @classmethod
    def _norm(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v else None

    @field_validator("branch_name")
    @classmethod
    def _branch(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None

    @model_validator(mode="after")
    def _owner_required(self):
        if self.parent_id is None and (not self.owner_phone or not self.owner_full_name):
            raise ValueError("Direktor telefoni va ismi kiritilishi shart")
        if self.parent_id is None and self.branch_name:
            raise ValueError("Filial yorlig'i faqat filial uchun")
        return self

    @field_validator("slug")
    @classmethod
    def _not_reserved(cls, v: str) -> str:
        # Havola panel manzili ham bo'ladi (www.chronix.uz/<havola>): tizim yo'llari bilan to'qnashmasin
        if v in RESERVED_SLUGS:
            raise ValueError("Bu havola band, boshqasini tanlang")
        return v

    @field_validator("owner_password")
    @classmethod
    def _strong(cls, v: str | None) -> str | None:
        if v:
            validate_password_strength(v)
        return v or None

    @field_validator("region")
    @classmethod
    def _region(cls, v: str | None) -> str | None:
        return _known_region(v)


class BusinessOut(BaseModel):
    id: int
    name: str
    slug: str
    status: str
    owner_member_id: int


class StatusIn(BaseModel):
    status: Literal["active", "blocked"]


class BusinessDeleteIn(BaseModel):
    confirm_name: str = Field(max_length=120)       # tasodifan o'chirmaslik uchun nomini qayta yozadi


class BusinessStatusIn(BaseModel):
    status: Literal["pending", "active", "blocked"]


class ModuleToggle(BaseModel):
    enabled: bool
    expires_at: datetime | None = None


class ModuleOut(BaseModel):
    code: str
    name: str


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category_id: int | None = Field(default=None, ge=1)
    region: str | None = Field(default=None, max_length=80)
    city: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=300)
    lat: float | None = Field(default=None, ge=37, le=46)      # O'zbekiston hududi (sql/076)
    lng: float | None = Field(default=None, ge=55, le=74)
    parent_id: int | None = Field(default=None, ge=1)        # null = asosiy kompaniya (tarmoqdan ajratish)
    branch_name: str | None = Field(default=None, max_length=80)

    @field_validator("region")
    @classmethod
    def _region(cls, v: str | None) -> str | None:
        return _known_region(v)

    @field_validator("branch_name")
    @classmethod
    def _branch(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None

    @model_validator(mode="after")
    def _pair(self):
        if ("lat" in self.model_fields_set) != ("lng" in self.model_fields_set) or (self.lat is None) != (self.lng is None):
            raise ValueError("Lokatsiya uchun kenglik va uzunlik birga beriladi")
        return self


class BusinessAdminOut(BaseModel):
    id: int
    name: str
    slug: str
    category_id: int
    region: str | None
    city: str | None
    address: str | None
    lat: float | None
    lng: float | None
    status: str
    is_active: bool
    subscription_ends_at: datetime | None
    operational: bool
    monthly_fee: int = 0
    plan_id: int | None = None
    plan_name: str | None = None
    last_payment_at: datetime | None = None
    last_payment_amount: int | None = None
    last_payment_method: str | None = None
    paid_total: int = 0
    owner_name: str | None
    owner_phone: str | None
    owner_member_id: int | None = None
    parent_id: int | None = None          # filial bo'lsa — asosiy kompaniya
    parent_name: str | None = None
    branch_name: str | None = None
    branch_count: int = 0                 # asosiy kompaniyaning filiallari soni
    owner_password_status: Literal["none", "issued", "temporary", "own"] | None
    owner_password_changed_at: datetime | None
    owner_password_self_changed: bool = False           # hozirgi parolni direktorning o'zi almashtirgan (sql/091)
    staff_count: int
    service_count: int = 0
    hours_count: int = 0
    photo_count: int = 0
    rating_avg: float = 0
    rating_count: int = 0
    owner_user_id: int | None = None
    owner_status: str | None = None                       # active | blocked
    owner_last_login_at: datetime | None = None
    type_name: str | None = None
    modules: list[str]
    location_request: LocationRequestOut | None = None    # direktor qo'ygan, hali tasdiqlanmagan joy (sql/089)


class SubscriptionRenew(BaseModel):
    days: int = Field(ge=1, le=3660)
    # Summani server tarif va muddatdan o'zi hisoblaydi (GET .../subscription/quote). Bu maydon — oynada
    # ko'ringan summa: yuborilsa va hisob bilan mos kelmasa (narx shu orada o'zgargan) — 409, yozilmaydi.
    amount: int | None = Field(default=None, ge=0, le=10**12)
    # Obuna to'lovi faqat Payme yoki Click orqali (naqd, karta, bank o'tkazmasi, "bepul" — yo'q).
    # Bepul muddat tuzatish — alohida: PATCH .../subscription (to'lov tarixiga yozilmaydi)
    method: Literal["payme", "click"]
    note: str | None = Field(default=None, max_length=300)


class RenewQuoteLine(BaseModel):
    kind: str                       # base / branch / module / charges
    label: str
    amount: int                     # oylik (charges — to'lanmagan qarz summasi)


class RenewQuoteOut(BaseModel):
    """Qo'lda uzaytirish narxi: tarmoqning oylik narxi (onlayn to'lov bilan bir xil) × muddat + to'lanmagan qarzlar."""
    business_id: int                # obuna yoziladigan muassasa (filial bo'lsa — tarmoq boshi)
    plan_name: str | None
    monthly: int                    # tarmoq oylik narxi (asosiy + filiallar + pullik modullar)
    days: int
    months: int | None              # 30/60/90/180 kun -> 1/2/3/6 oy; 365 kun -> 12 oy; boshqasi — kunbay
    discount_pct: int               # paket chegirmasi (faqat oylarga to'g'ri kelsa)
    period_amount: int
    charges_amount: int
    amount: int
    lines: list[RenewQuoteLine]


class SubscriptionPaymentOut(BaseModel):
    id: int
    business_id: int | None
    business_name: str
    days: int
    amount: int
    method: str
    note: str | None
    ends_at: datetime
    created_by_name: str | None
    created_at: datetime


class UserMembershipBrief(BaseModel):
    business_id: int
    business_name: str
    role: str


class UserAdminOut(BaseModel):
    id: int
    phone: str
    full_name: str
    status: str
    is_superadmin: bool
    created_at: datetime
    last_login_at: datetime | None
    memberships: list[UserMembershipBrief]
    client_of: int                                              # nechta muassasada mijoz kartasi bor


class UserAdminPage(BaseModel):
    total: int
    items: list[UserAdminOut]


class AuditOut(BaseModel):
    id: int
    business_id: int | None
    business_name: str | None
    user_id: int | None
    user_name: str | None
    user_phone: str | None
    action: str
    entity_type: str
    entity_id: int | None
    changes: dict | list | None
    created_at: datetime


class BusinessExpiry(BaseModel):
    id: int
    name: str
    subscription_ends_at: datetime
    owner_phone: str | None


class CountRow(BaseModel):
    key: str
    label: str
    count: int
    label_ru: str | None = None          # ruscha panel uchun (muassasa turi)


class DailyPoint(BaseModel):
    day: date
    bookings: int
    new_clients: int


class MonthlyRevenue(BaseModel):
    month: str                                                  # 'YYYY-MM'
    amount: int
    count: int


class RatingRow(BaseModel):
    id: int
    name: str
    category: str
    category_ru: str | None = None
    rating_avg: float
    rating_count: int


class PlatformStats(BaseModel):
    businesses_total: int
    businesses_operational: int
    businesses_suspended: int
    businesses_pending: int                                     # ariza: Super Admin tasdig'ini kutmoqda
    businesses_blocked: int
    businesses_listed: int                                      # ilovada ko'rinadi
    expiring_soon: list[BusinessExpiry]
    by_type: list[CountRow]
    users_total: int
    clients_total: int                                          # hech qayerda xodim emas
    staff_total: int
    bookings_today: int
    bookings_30d: int
    bookings_30d_prev: int
    daily: list[DailyPoint]
    revenue_this_month: int
    revenue_prev_month: int
    revenue_monthly: list[MonthlyRevenue]
    recent_payments: list[SubscriptionPaymentOut]
    reviews_total: int = 0
    reviews_30d: int = 0
    rating_avg: float | None = None                             # barcha (yashirilmagan) baholar o'rtachasi
    rating_top: list[RatingRow] = []
    rating_low: list[RatingRow] = []


class SubscriptionUpdate(BaseModel):
    is_active: bool | None = None
    subscription_ends_at: datetime | None = None          # maydon yuborilib null bo'lsa: muddatsiz
    monthly_fee: int | None = Field(default=None, ge=0, le=100_000_000)   # so'm/oy; berilsa — maxsus narx (tarifsiz)
    plan_id: int | None = Field(default=None, ge=1)       # tarif tanlansa, narx tarifdan olinadi


# ─── Xodimlar ───────────────────────────────────────────────────────────────
class MemberCreate(_Phone):
    full_name: str = Field(min_length=2, max_length=120)
    role: Literal["manager", "receptionist", "staff"]     # 'owner' ni faqat Super Admin beradi
    title: str | None = Field(default=None, max_length=80)
    password: str | None = Field(default=None, max_length=128)    # boshlang'ich (vaqtinchalik) parol

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str | None) -> str | None:
        if v:
            validate_password_strength(v)
        return v or None


class MemberUpdate(BaseModel):
    role: Literal["manager", "receptionist", "staff"] | None = None
    title: str | None = Field(default=None, max_length=80)
    is_active: bool | None = None
    is_bookable: bool | None = None


class MemberOut(BaseModel):
    id: int
    user_id: int
    role: str
    full_name: str
    phone: str
    title: str | None
    is_active: bool
    is_bookable: bool
    password_block: str | None                            # None: joriy foydalanuvchi parolni o'rnata oladi
    password_status: Literal["none", "issued", "temporary", "own"]  # parolning o'zi hech kimga ko'rinmaydi
    password_changed_at: datetime | None


class IssuedPasswordOut(BaseModel):
    """Rahbar bergan parol: odam o'z parolini qo'ymaguncha ko'rinadi, keyin None."""
    password: str | None
    status: Literal["none", "issued", "temporary", "own"]
    changed_at: datetime | None


class PhoneMembership(BaseModel):
    business_id: int
    business_name: str
    role: str


class PhoneLookupOut(BaseModel):
    phone: str
    exists: bool
    full_name: str | None = None
    memberships: list[PhoneMembership] = []


class OwnerChange(_Phone):
    """Super Admin: muassasa direktorini almashtirish (yoki shu odamning ismini tuzatish)."""
    full_name: str = Field(min_length=2, max_length=120)
    password: str | None = Field(default=None, max_length=128)        # yangi direktorning boshlang'ich paroli
    previous: Literal["manager", "remove"] = "manager"                 # eski direktor: menejer bo'lib qoladi / chiqariladi

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("password")
    @classmethod
    def _strong(cls, v: str | None) -> str | None:
        if v:
            validate_password_strength(v)
        return v or None


class MemberPasswordIn(BaseModel):
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _strong(cls, v: str) -> str:
        validate_password_strength(v)
        return v


class MemberPermissionOut(BaseModel):
    code: str
    description: str | None
    module_code: str | None
    module_enabled: bool
    role_default: bool                                    # rol bo'yicha beriladimi
    override: bool | None                                 # None: shaxsiy istisno yo'q
    effective: bool                                       # hozir amalda bormi


class PermissionOverride(BaseModel):
    granted: bool | None                                  # None — istisnoni olib tashlash (rol standarti)
