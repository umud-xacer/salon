from datetime import date

from pydantic import BaseModel

from app.schemas.finance import LedgerTotals


class MoneyStats(BaseModel):
    income: int            # to'langan
    refunds: int           # qaytarilgan
    net_income: int        # income - refunds
    expenses: int          # xarajatlar (to'langan oyliklar ham shu yerda)
    profit: int            # net_income - expenses
    prev_net_income: int   # oldingi teng davr — o'sishni ko'rsatish uchun
    prev_profit: int


class MethodRow(BaseModel):
    method: str
    income: int
    refunds: int


class ExpenseRow(BaseModel):
    name: str
    amount: int


class BookingStats(BaseModel):
    total: int
    by_status: dict[str, int]
    by_source: dict[str, int]
    completed: int
    completed_revenue: int
    avg_check: int
    cancel_rate: float     # foiz
    no_show: int = 0           # "Kelmadi" belgilangan + vaqti tugagan, kelmagan (belgilanmagan)
    no_show_unmarked: int = 0  # shundan hech kim belgilamagan (vaqti tugagan, "Mijoz keldi" yo'q)
    unclosed: int = 0          # mijoz kelgan/boshlangan, vaqti tugagan, lekin yakunlanmagan
    awaiting_payment: int = 0      # yakunlangan, to'lovi tasdiqlanmagan (completed/summaga kirmagan)
    awaiting_payment_sum: int = 0  # ularning summasi (chegirmadan keyin)


class ServiceRow(BaseModel):
    name: str
    name_ru: str | None = None
    count: int
    revenue: int


class CategoryRow(BaseModel):
    category_id: int | None        # None = bo'limsiz xizmatlar
    name: str | None
    name_ru: str | None = None
    count: int
    revenue: int


class StaffRow(BaseModel):
    member_id: int
    name: str
    bookings: int
    completed: int
    no_show: int    # "Kelmadi" belgilangan + vaqti tugagan va mijoz kelmagan (reports._OVERDUE)
    no_show_unmarked: int = 0  # shundan belgilanmagan
    unclosed: int = 0          # mijoz kelgan/boshlangan, vaqti tugagan, yakunlanmagan
    cancelled: int = 0
    awaiting_payment: int = 0  # yakunlangan, lekin "To'lov qabul qilindi" bosilmagan — summaga kirmagan (sql/080)
    revenue: int    # xizmatni bajargan ijrochi bo'yicha (qatorlar ulushi), chegirmadan keyin
    services: int = 0  # bajargan xizmat qatorlari (bajarilgan bronlarda)
    # Summa tafsiloti (TZ 2026-12-11): gross - discount = revenue
    gross: int = 0                        # xodim bajargan xizmatlar narxi, chegirmasiz
    discount: int = 0                     # shu xizmatlarga tushgan chegirma ulushi
    commission_percent: float | None = None   # Oylik foizi (ko'rish huquqi bo'lsa)
    commission: int | None = None         # revenue x foiz — xodimga (taxminiy; oylik to'lov sanasi bo'yicha)


class StaffTotals(BaseModel):
    services_gross: int    # "Xizmatlar" jadvalidagi jami (chegirmasiz, "Muassasa hisobiga" bilan)
    house_gross: int       # shundan "Muassasa hisobiga" — hech bir xodimga yozilmaydi
    gross: int             # xodimlar bajargan xizmatlar (chegirmasiz)
    revenue: int           # xodimlar summasi (chegirmadan keyin)


class ClientStats(BaseModel):
    total: int
    new: int
    returning: int


class CancelReasonRow(BaseModel):
    reason: str | None             # None = sababsiz bekor qilingan
    count: int


class DayRow(BaseModel):
    date: date
    income: int
    refunds: int
    expenses: int
    bookings: int


class ReportOut(BaseModel):
    date_from: date
    date_to: date
    ledger: LedgerTotals   # kelgan mijozlar hisobi: narx - chegirma - bonus = olindi + qarz
    money: MoneyStats
    methods: list[MethodRow]
    expenses_by_category: list[ExpenseRow]
    bookings: BookingStats
    services: list[ServiceRow]
    categories: list[CategoryRow] = []     # bo'limlar bo'yicha (bajarilgan bronlardagi xizmatlar)
    staff: list[StaffRow]
    staff_totals: StaffTotals | None = None
    cancel_reasons: list[CancelReasonRow] = []   # bekor qilingan bronlar sabablari bo'yicha
    clients: ClientStats
    daily: list[DayRow]
