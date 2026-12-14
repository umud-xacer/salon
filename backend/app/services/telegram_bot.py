"""Telegram Bot API: kirish botining xabarlari va webhook o'rnatish. Token faqat serverda."""
import logging

import httpx

from app.core.config import get_settings

log = logging.getLogger("telegram")
API = "https://api.telegram.org"
# httpx har so'rov manzilini INFO'da yozadi, manzilda esa bot tokeni bor — token logga tushmasin
logging.getLogger("httpx").setLevel(logging.WARNING)


class TelegramError(Exception):
    pass


class TelegramBlocked(TelegramError):
    """Foydalanuvchi botni bloklagan, o'chirgan yoki hisobi yo'q: qayta urinish foydasiz, o'zi botni ochishi kerak."""


def _call(method: str, payload: dict, *, admin: bool = False) -> dict:
    """admin — Super Admin boti (SUPERADMIN_BOT_TOKEN), aks holda kirish va xabarlar boti."""
    s = get_settings()
    token = s.superadmin_bot_token if admin else s.telegram_bot_token
    if token is None:
        raise TelegramError("bot token sozlanmagan")
    url = f"{API}/bot{token.get_secret_value()}/{method}"
    try:
        r = httpx.post(url, json=payload, timeout=10)
    except httpx.HTTPError as e:
        raise TelegramError(f"{method}: tarmoq xatosi {type(e).__name__}") from None
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code != 200 or not data.get("ok"):
        description = str(data.get("description", ""))
        gone = r.status_code == 403 or (r.status_code == 400 and "chat not found" in description.lower())
        raise (TelegramBlocked if gone else TelegramError)(f"{method}: {r.status_code} {description}")
    return data.get("result") or {}


def send_message(chat_id: int, text: str, reply_markup: dict | None = None, *, raise_blocked: bool = False) -> bool:
    """Xatoni yutadi (log) — foydalanuvchiga javob yuborilmasa ham kirish jarayoni buzilmasin.
    False — yuborilmadi. raise_blocked — bot bloklangan bo'lsa TelegramBlocked (chaqiruvchi sababini ko'rsatadi)."""
    payload: dict = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
    if reply_markup is not None:
        payload["reply_markup"] = reply_markup
    try:
        _call("sendMessage", payload)
        return True
    except TelegramError as e:
        log.warning("Telegram xabari yuborilmadi: %s", e)
        if raise_blocked and isinstance(e, TelegramBlocked):
            raise
        return False


def set_webhook(url: str) -> dict:
    s = get_settings()
    secret = s.telegram_webhook_secret.get_secret_value() if s.telegram_webhook_secret else None
    if not secret:
        raise TelegramError("TELEGRAM_WEBHOOK_SECRET sozlanmagan")
    return _call("setWebhook", {"url": url, "secret_token": secret, "allowed_updates": ["message"],
                                "drop_pending_updates": True})


CONTACT_KEYBOARD = {
    "keyboard": [[{"text": "📱 Raqamni yuborish / Отправить номер", "request_contact": True}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}
REMOVE_KEYBOARD = {"remove_keyboard": True}
