"""Yordam boti: murojaatlar (sql/104_support.sql).

Foydalanuvchi botdagi ro'yxatda yo'q muammosini yozadi -> murojaat. Kirgan foydalanuvchi o'z hisobi bilan,
chronix.uz mehmoni esa maxfiy kalit bilan (kalit brauzerda qoladi, bazada faqat sha256). Matndagi karta raqami,
parol va boshqa telefon raqamlari saqlanishdan oldin yashiriladi. Rate-limit bazada (app.support_create).
"""
import hashlib
import re
import secrets
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import client_meta, get_db, get_public_db, require_superadmin
from app.core.config import get_settings
from app.core.security import normalize_phone

router = APIRouter(prefix="/support", tags=["support"])
admin_router = APIRouter(prefix="/superadmin/support", tags=["support"], dependencies=[Depends(require_superadmin)])

Category = Literal["map", "password", "signup", "push", "booking", "payment", "account", "feature", "other"]
Platform = Literal["web", "android", "ios", "panel"]
Status = Literal["new", "investigating", "fixed", "invalid", "closed"]

_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_PHONE = re.compile(r"(?<![\w+])\+?\d[\d ()-]{7,}\d")
_SECRET = re.compile(r"(?i)\b(parol(?:im)?|пароль|password|pass|pin|kod|код|code)\b\s*[:=\-]?\s*\S+")


def mask_pii(s: str) -> str:
    """Karta raqami, parol/kod va telefon raqamlari murojaat matnida saqlanmaydi."""
    s = _CARD.sub("[karta yashirildi]", s)
    s = _SECRET.sub(lambda m: f"{m.group(1)}: [yashirildi]", s)
    return _PHONE.sub("[telefon yashirildi]", s)


def _hash(v: str) -> str:
    return hashlib.sha256(v.encode()).hexdigest()


def _ip_hash(ip: str | None) -> str:
    """IP o'zi saqlanmaydi: maxfiy tuz bilan hash — faqat soatlik cheklov uchun."""
    return _hash(f"support|{get_settings().jwt_secret.get_secret_value()}|{ip or '-'}")


class TicketIn(BaseModel):
    platform: Platform
    category: Category
    screen: str | None = Field(default=None, max_length=80)
    app_version: str | None = Field(default=None, max_length=40)
    device: str | None = Field(default=None, max_length=120)
    message: str = Field(min_length=5, max_length=2000)

    contact: str | None = Field(default=None, max_length=40)       # bog'lanish raqami (akkauntnikidan boshqa bo'lsa)
    about_phone: str | None = Field(default=None, max_length=40)   # murojaat boshqa akkaunt haqida bo'lsa — o'sha raqam

    @field_validator("message")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = v.strip()                                          # yashirish endpoint'da: avval boshqa akkaunt raqami olinadi
        if len(mask_pii(v)) < 5:
            raise ValueError("Muammoni qisqacha yozing (kamida 5 belgi)")
        return v

    @field_validator("contact", "about_phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if not v or not v.strip() or v.strip() in ("+", "+998"):
            return None
        try:
            return normalize_phone(v)
        except ValueError:
            raise ValueError("Telefon raqami noto'g'ri. Namuna: +998901234567")


class GuestTicketIn(TicketIn):
    @model_validator(mode="after")
    def _required(self) -> "GuestTicketIn":
        if not self.contact:                                   # kirmagan mehmonga javob faqat shu raqam orqali
            raise ValueError("Javob berishimiz uchun telefon raqamingizni yozing")
        return self


def detect_other_account(message: str, own: set[str]) -> str | None:
    """Matnda yozilgan (o'ziniki bo'lmagan) birinchi to'g'ri telefon raqami — murojaat o'sha akkaunt haqida."""
    for m in _PHONE.finditer(message):
        try:
            p = normalize_phone(m.group(0))
        except ValueError:
            continue
        if p not in own:
            return p
    return None


class TicketOut(BaseModel):
    id: int
    category: str
    message: str
    status: str
    admin_note: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class CreatedOut(BaseModel):
    id: int
    key: str | None = None                                  # faqat mehmonga: o'z murojaatini ko'rish uchun


def _create(db: Session, body: TicketIn, key_hash: str | None, ip_hash: str | None, own_phone: str | None) -> int:
    own = {p for p in (own_phone, body.contact) if p}
    about = body.about_phone if body.about_phone and body.about_phone not in own else detect_other_account(body.message, own)
    tid = db.scalar(text("""SELECT app.support_create(:p, :c, :s, :v, :d, :m, :ct, :k, :ip, :ab)"""),
                    {"p": body.platform, "c": body.category, "s": body.screen, "v": body.app_version, "d": body.device,
                     "m": mask_pii(body.message), "ct": body.contact, "k": key_hash, "ip": ip_hash, "ab": about})
    db.commit()
    return tid


@router.post("/tickets", response_model=CreatedOut, status_code=201)
def create_ticket(body: TicketIn, request: Request, db: Session = Depends(get_db)):
    _, ip = client_meta(request)
    return CreatedOut(id=_create(db, body, None, _ip_hash(ip), db.info["user"].phone))


@router.post("/guest-tickets", response_model=CreatedOut, status_code=201)
def create_guest_ticket(body: GuestTicketIn, request: Request, db: Session = Depends(get_public_db)):
    _, ip = client_meta(request)
    key = secrets.token_urlsafe(32)
    return CreatedOut(id=_create(db, body, _hash(key), _ip_hash(ip), None), key=key)


@router.get("/tickets", response_model=list[TicketOut])
def my_tickets(db: Session = Depends(get_db)):
    rows = db.execute(text("""SELECT id, category, message, status, admin_note, created_at, resolved_at
                                FROM support_tickets WHERE user_id = app.uid() ORDER BY created_at DESC LIMIT 50""")).mappings()
    return [TicketOut(**r) for r in rows]


@router.get("/guest-tickets", response_model=list[TicketOut])
def guest_tickets(x_support_keys: str = Header(default="", max_length=2000), db: Session = Depends(get_public_db)):
    keys = [k for k in x_support_keys.split(",") if 20 <= len(k) <= 100][:20]
    if not keys:
        return []
    rows = db.execute(text("SELECT * FROM app.support_by_keys(:h)"), {"h": [_hash(k) for k in keys]}).mappings()
    return [TicketOut(**r) for r in rows]


# ─── Super Admin ────────────────────────────────────────────────────────────────────────────────────────────
class AdminTicketOut(TicketOut):
    platform: str
    screen: str | None = None
    app_version: str | None = None
    device: str | None = None
    contact: str | None = None
    who: str | None = None
    user_id: int | None = None
    account: str | None = None          # akkaunt rollari: "Direktor · Salon X", "Mijoz"
    about_phone: str | None = None      # murojaat boshqa akkaunt haqida bo'lsa
    about_who: str | None = None
    updated_at: datetime


class SummaryRow(BaseModel):
    category: str
    screen: str | None
    platform: str
    tickets: int
    people: int
    open: int
    last_at: datetime


class SummaryOut(BaseModel):
    total: int
    open: int
    fixed: int
    invalid: int
    last_7d: int
    groups: list[SummaryRow]


class StatusIn(BaseModel):
    status: Status
    note: str | None = Field(default=None, max_length=1000)


@admin_router.get("/tickets", response_model=list[AdminTicketOut])
def admin_tickets(status: Status | None = None, category: Category | None = None,
                  limit: int = Query(200, ge=1, le=500), db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT t.id, t.category, t.message, t.status, t.admin_note, t.created_at, t.resolved_at, t.platform, t.screen,
               t.app_version, t.device, t.contact, t.user_id, t.updated_at,
               CASE WHEN u.id IS NOT NULL THEN 'Akkaunt #' || u.id || ' · ' || coalesce(nullif(u.full_name, ''), 'Ismsiz')
                                               || ' · ' || u.phone
                    ELSE 'Mehmon (kirmagan)' END AS who,
               (SELECT string_agg(CASE m.role WHEN 'owner' THEN 'Direktor' WHEN 'manager' THEN 'Menejer'
                                              WHEN 'receptionist' THEN 'Administrator' ELSE 'Xodim' END || ' · ' || b.name, '; ' ORDER BY m.id)
                  FROM business_members m JOIN businesses b ON b.id = m.business_id
                 WHERE m.user_id = t.user_id AND m.is_active) AS account,
               t.about_phone,
               CASE WHEN t.about_phone IS NULL THEN NULL
                    WHEN a.id IS NULL THEN 'Akkaunt topilmadi'
                    ELSE 'Akkaunt #' || a.id || ' · ' || coalesce(nullif(a.full_name, ''), 'Ismsiz') END AS about_who
          FROM support_tickets t LEFT JOIN users u ON u.id = t.user_id
          LEFT JOIN users a ON a.phone = t.about_phone AND a.status <> 'deleted'
         WHERE (CAST(:s AS text) IS NULL OR t.status = :s) AND (CAST(:c AS text) IS NULL OR t.category = :c)
         ORDER BY (t.status IN ('new', 'investigating')) DESC, t.created_at DESC
         LIMIT :l"""), {"s": status, "c": category, "l": limit}).mappings()
    return [AdminTicketOut(**r) for r in rows]


@admin_router.get("/summary", response_model=SummaryOut)
def admin_summary(db: Session = Depends(get_db)):
    """Eng ko'p uchrayotgan muammolar: toifa + ekran + platforma bo'yicha guruh, nechta odamda."""
    head = db.execute(text("""
        SELECT count(*) AS total, count(*) FILTER (WHERE status IN ('new', 'investigating')) AS open,
               count(*) FILTER (WHERE status = 'fixed') AS fixed, count(*) FILTER (WHERE status = 'invalid') AS invalid,
               count(*) FILTER (WHERE created_at > now() - interval '7 days') AS last_7d
          FROM support_tickets""")).mappings().one()
    groups = db.execute(text("""
        SELECT category, screen, platform, count(*) AS tickets,
               count(DISTINCT coalesce(user_id::text, key_hash)) AS people,
               count(*) FILTER (WHERE status IN ('new', 'investigating')) AS open, max(created_at) AS last_at
          FROM support_tickets
         WHERE created_at > now() - interval '90 days'
         GROUP BY category, screen, platform
         ORDER BY people DESC, tickets DESC, last_at DESC
         LIMIT 50""")).mappings()
    return SummaryOut(**head, groups=[SummaryRow(**g) for g in groups])


@admin_router.patch("/tickets/{ticket_id}", status_code=204)
def admin_set_status(ticket_id: int, body: StatusIn, db: Session = Depends(get_db)):
    db.execute(text("SELECT app.support_set_status(:i, :s, :n)"), {"i": ticket_id, "s": body.status, "n": body.note})
    db.commit()
