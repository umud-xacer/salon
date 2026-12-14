from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.core.security import normalize_phone

MAX_AMOUNT = 1_000_000_000_000

Method = Literal["cash", "card", "click", "payme", "uzum"]


class PaymentIn(BaseModel):
    amount: int = Field(gt=0, le=MAX_AMOUNT)
    method: Method
    note: str | None = Field(default=None, max_length=500)


class RefundIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PaymentOut(BaseModel):
    id: int
    appointment_id: int | None
    amount: int
    method: str
    status: str
    paid_at: datetime
    note: str | None
    received_by_name: str | None
    client_name: str | None
    refunded_at: datetime | None
    refund_reason: str | None
    refunded_by_name: str | None


class AppointmentPayments(BaseModel):
    appointment_id: int
    payable: bool
    price: int                                      # chegirmasiz narx
    discount: int                                   # bonusdan tashqari chegirma
    bonus: int
    total: int                                      # price - discount - bonus
    paid: int
    due: int
    payments: list[PaymentOut]
    status: str | None = None                       # bron holati: "To'lov qabul qilindi" faqat completed'da
    payment_confirmed_at: datetime | None = None    # to'lov tasdiqlangan vaqt (hisobot/oylikka shundan keyin tushadi)


class ConfirmPaymentIn(BaseModel):
    method: Literal["cash", "card", "click", "payme", "uzum"] = "cash"
    note: str | None = Field(default=None, max_length=300)


class UnpaidAppointment(BaseModel):
    id: int
    starts_at: datetime
    status: str
    client_name: str | None
    member_name: str | None
    services: list[str]
    services_ru: list[str] = []
    due: int


class MethodTotal(BaseModel):
    method: str
    income: int
    refunds: int


class DiscountIn(BaseModel):
    """So'mda. Jami narxdan (to'langan qismi chiqarilib) oshmasligini baza tekshiradi."""
    discount: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    bonus: int = Field(default=0, ge=0, le=MAX_AMOUNT)


class CashWalkInIn(BaseModel):
    """Ko'chadan kelgan mijoz: ism va telefon ixtiyoriy. method=None — pul hali olinmagan (qarz)."""
    key: UUID                                       # bitta oyna — bitta kalit: qayta yuborilsa dublikat yozilmaydi
    member_id: int = Field(ge=1)
    service_ids: list[Annotated[int, Field(ge=1)]] = Field(min_length=1, max_length=30)
    client_name: str | None = Field(default=None, max_length=120)
    client_phone: str | None = None
    discount: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    bonus: int = Field(default=0, ge=0, le=MAX_AMOUNT)
    expected_price: int = Field(ge=0, le=MAX_AMOUNT)
    method: Method | None = None
    note: str | None = Field(default=None, max_length=500)

    @field_validator("client_phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        return normalize_phone(v) if v and v.strip() else None


class LedgerTotals(BaseModel):
    """price - discount - bonus = paid + due (har doim)."""
    visits: int = 0
    walk_ins: int = 0
    price: int = 0
    discount: int = 0
    bonus: int = 0
    paid: int = 0
    due: int = 0
    debtors: int = 0


class LedgerVisit(BaseModel):
    id: int
    starts_at: datetime
    status: str
    source: str
    client_name: str | None
    nameless: bool                                  # ismi so'ralmagan (umumiy yozuv)
    member_name: str | None
    services: list[str]
    services_ru: list[str] = []
    price: int
    discount: int
    bonus: int
    paid: int
    due: int
    methods: list[str]


class CashPeriod(BaseModel):
    """Kassa sahifasi: kelgan mijozlar hisobi + kassaga tushgan pul."""
    date_from: date
    date_to: date
    totals: LedgerTotals
    visits: list[LedgerVisit]
    income: int
    refunds: int
    expenses: int | None          # finance.view bo'lmasa ko'rsatilmaydi
    net: int | None
    methods: list[MethodTotal]
    payments: list[PaymentOut]


class CashDay(BaseModel):
    date: date
    income: int
    refunds: int
    expenses: int | None          # finance.view bo'lmasa ko'rsatilmaydi
    net: int | None
    methods: list[MethodTotal]
    unpaid: list[UnpaidAppointment]
    payments: list[PaymentOut]


class ExpenseCategoryIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class ExpenseCategoryOut(BaseModel):
    id: int
    name: str


class ExpenseIn(BaseModel):
    category_id: int | None = Field(default=None, ge=1)
    amount: int = Field(gt=0, le=MAX_AMOUNT)
    spent_at: date
    note: str | None = Field(default=None, max_length=500)


class ExpenseOut(BaseModel):
    id: int
    category_id: int | None
    category_name: str | None
    amount: int
    spent_at: date
    note: str | None
    created_by_name: str | None


class ExpenseList(BaseModel):
    total: int
    items: list[ExpenseOut]
