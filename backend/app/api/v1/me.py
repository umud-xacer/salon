"""Foydalanuvchining o'z ma'lumotlari: sevimli salonlar, Telegram bildirishnomalarini ulash."""
import secrets
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core import security
from app.core.config import get_settings
from app.api.v1.catalog import _CARD_COLUMNS, _PUBLIC_WHERE
from app.schemas.catalog import BusinessCard
from app.services.auth_service import mask_phone

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/favorites", response_model=list[BusinessCard])
def favorites(db: Session = Depends(get_db)):
    """Yopilgan yoki yashirilgan salon ro'yxatda ko'rinmaydi, lekin yozuv saqlanadi."""
    rows = db.execute(text(f"""
        SELECT {_CARD_COLUMNS}
          FROM favorite_businesses f
          JOIN businesses b ON b.id = f.business_id
          JOIN business_categories c ON c.id = b.category_id
         WHERE f.user_id = app.uid() AND {_PUBLIC_WHERE}
         ORDER BY f.created_at DESC
         LIMIT 200
    """)).mappings()
    return [BusinessCard(**r) for r in rows]


@router.get("/favorites/ids", response_model=list[int])
def favorite_ids(db: Session = Depends(get_db)):
    return list(db.scalars(text("SELECT business_id FROM favorite_businesses WHERE user_id = app.uid()")))


@router.put("/favorites/{business_id}", status_code=204)
def add_favorite(business_id: int = Path(ge=1), db: Session = Depends(get_db)):
    public = db.scalar(text(f"SELECT 1 FROM businesses b WHERE b.id = :id AND {_PUBLIC_WHERE}"), {"id": business_id})
    if public is None:
        raise HTTPException(404, detail={"code": "not_found", "message": "Salon topilmadi"})
    db.execute(text("""
        INSERT INTO favorite_businesses (user_id, business_id) VALUES (app.uid(), :id) ON CONFLICT DO NOTHING
    """), {"id": business_id})
    db.commit()


@router.delete("/favorites/{business_id}", status_code=204)
def remove_favorite(business_id: int = Path(ge=1), db: Session = Depends(get_db)):
    db.execute(text("DELETE FROM favorite_businesses WHERE user_id = app.uid() AND business_id = :id"),
               {"id": business_id})
    db.commit()


# ─── Telegram bildirishnomalari (sql/078, TZ 2026-12-11) ─────────────────────────────────────────
# Xodimga "Yangi bron" Telegram'da ham keladi — telefon uyqu/fon holatida ham. Ulash: bir martalik maxfiy havola
# faqat shu foydalanuvchiga; bot raqamni (kontakt) so'raydi va u profil raqamiga teng bo'lsagina bog'laydi (sql/082).
class TelegramLinkOut(BaseModel):
    url: str
    expires_in: int


class TelegramStatusOut(BaseModel):
    linked: bool                          # xabarlar keladigan, xatosi ma'lum bo'lmagan ulanish (eski ilovalar shunga qaraydi)
    status: Literal["off", "ok", "unverified", "mismatch"]
    phone: str                            # profil raqami — Telegram shu raqamda bo'lishi kerak
    telegram_phone: str | None = None     # mos kelmagan Telegram raqami (yashirilgan): ulangan yoki oxirgi urinish
    available: bool


@router.get("/telegram", response_model=TelegramStatusOut)
def telegram_status(db: Session = Depends(get_db)):
    r = db.execute(text("SELECT status, phone, tg_phone FROM app.my_telegram_status()")).mappings().one()
    return TelegramStatusOut(linked=r["status"] in ("ok", "unverified"), status=r["status"], phone=r["phone"],
                             telegram_phone=mask_phone(r["tg_phone"]) if r["tg_phone"] else None,
                             available=get_settings().telegram_login_enabled)


@router.delete("/telegram", status_code=204)
def telegram_unlink(db: Session = Depends(get_db)):
    db.execute(text("SELECT app.telegram_unlink()"))
    db.commit()


@router.post("/telegram-link", response_model=TelegramLinkOut)
def telegram_link(db: Session = Depends(get_db)):
    s = get_settings()
    if not s.telegram_login_enabled:
        raise HTTPException(503, detail={"code": "telegram_unavailable", "message": "Telegram hozircha ulanmagan"})
    nonce = secrets.token_urlsafe(24)
    db.execute(text("SELECT app.telegram_link_start(:h, :ttl)"),
               {"h": security.hash_token(nonce), "ttl": s.telegram_login_ttl_seconds})
    db.commit()
    return TelegramLinkOut(url=f"https://t.me/{s.telegram_bot_username}?start={nonce}",
                           expires_in=s.telegram_login_ttl_seconds)
