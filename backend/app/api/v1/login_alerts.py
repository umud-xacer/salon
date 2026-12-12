"""Super Admin: panelga kirishlar ro'yxati va xabar boradigan raqamlarning Telegram holati (sql/083)."""
import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_superadmin
from app.core import security
from app.core.config import get_settings
from app.db.session import api_session, auth_session
from app.services.auth_service import mask_phone, superadmin_extra_phones

router = APIRouter(prefix="/superadmin/login-alerts", tags=["superadmin"], dependencies=[Depends(require_superadmin)])


class AlertPhone(BaseModel):
    phone: str                          # yashirilgan
    status: str                         # ok | unverified | mismatch | off | no_account


class AlertDelivery(BaseModel):
    phone: str
    status: str                         # sent | failed | mismatch | off | no_account


class LoginAlert(BaseModel):
    id: int
    created_at: datetime
    unread: bool
    ip: str | None
    device: str | None
    code_to: str | None
    telegram: list[AlertDelivery] | None      # None — hali yuborilmagan


class LoginAlertsOut(BaseModel):
    available: bool                     # bot sozlanganmi
    phones: list[AlertPhone]
    items: list[LoginAlert]


class LinkOut(BaseModel):
    url: str
    expires_in: int


def _targets(user_id: int) -> list:
    """Raqamlar holati kirish bazasi orqali: app_api boshqalarning Telegram bog'lanishini ko'rmaydi."""
    with auth_session() as adb:
        return list(adb.execute(text("SELECT phone, user_id, status FROM app.superadmin_login_targets(:u, :p)"),
                                {"u": user_id, "p": superadmin_extra_phones()}).mappings())


@router.get("", response_model=LoginAlertsOut)
def login_alerts(db: Session = Depends(get_db)):
    rows = db.execute(text("""
        SELECT id, created_at, read_at IS NULL AS unread, data FROM notifications
         WHERE user_id = app.uid() AND type = 'superadmin_login' ORDER BY created_at DESC, id DESC LIMIT 50
    """)).mappings()
    return LoginAlertsOut(
        available=get_settings().telegram_login_enabled,
        phones=[AlertPhone(phone=mask_phone(t["phone"]), status=t["status"]) for t in _targets(db.info["user"].id)],
        items=[LoginAlert(id=r["id"], created_at=r["created_at"], unread=r["unread"], ip=r["data"].get("ip"),
                          device=r["data"].get("device"), code_to=r["data"].get("code_to"),
                          telegram=r["data"].get("telegram")) for r in rows])


@router.get("/count")
def unread_count(db: Session = Depends(get_db)) -> dict:
    return {"unread": db.scalar(text("SELECT count(*) FROM notifications WHERE user_id = app.uid() "
                                     "AND type = 'superadmin_login' AND read_at IS NULL"))}


@router.post("/read", status_code=204)
def mark_read(db: Session = Depends(get_db)):
    db.execute(text("UPDATE notifications SET read_at = now() WHERE user_id = app.uid() "
                    "AND type = 'superadmin_login' AND read_at IS NULL"))
    db.commit()


@router.post("/phones/{index}/link", response_model=LinkOut)
def link_phone(index: int = Path(ge=0, le=20), db: Session = Depends(get_db)):
    """Raqamni bot bilan bog'lash havolasi. Havolaning o'zi huquq bermaydi: bot kontakt so'raydi va faqat shu
    raqamning o'zi kelsagina bog'laydi (sql/082)."""
    s = get_settings()
    if not s.telegram_login_enabled:
        raise HTTPException(503, detail={"code": "telegram_unavailable", "message": "Telegram hozircha ulanmagan"})
    targets = _targets(db.info["user"].id)
    if index >= len(targets):
        raise HTTPException(404, detail={"code": "not_found", "message": "Topilmadi"})
    if targets[index]["user_id"] is None:
        raise HTTPException(409, detail={"code": "no_account", "message": "Bu raqam Chronix'da ro'yxatdan o'tmagan. "
                                         "Avval shu raqam bilan Chronix ilovasiga bir marta kiring"})
    nonce = secrets.token_urlsafe(24)
    with api_session(targets[index]["user_id"]) as odb:         # so'rov o'sha raqam egasi nomiga ochiladi
        odb.execute(text("SELECT app.telegram_link_start(:h, :ttl)"),
                    {"h": security.hash_token(nonce), "ttl": s.telegram_login_ttl_seconds})
        odb.commit()
    return LinkOut(url=f"https://t.me/{s.telegram_bot_username}?start={nonce}", expires_in=s.telegram_login_ttl_seconds)
