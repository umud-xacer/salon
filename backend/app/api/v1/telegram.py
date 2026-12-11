"""Telegram kirish botining webhooki. Telegram faqat sir sarlavha bilan chaqiradi (setWebhook secret_token).

Bot vazifasi bitta: ilovadan kelgan /start <nonce> dan keyin foydalanuvchining O'Z kontaktini olish.
Kontakt boshqa odamniki bo'lsa (contact.user_id != from.id) — rad etiladi.
"""
import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_auth_db
from app.core.config import get_settings
from app.services import auth_service, telegram_bot as tg

router = APIRouter(prefix="/telegram", tags=["telegram"])
log = logging.getLogger("telegram")
if not log.handlers:                  # API'da root logging sozlanmagan — kirish boti diagnostikasi ko'rinsin
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s:     telegram: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False

MSG = {
    "ask": "Chronix'ga kirish uchun pastdagi «📱 Raqamni yuborish» tugmasini bosing.\n\n"
           "Для входа в Chronix нажмите кнопку «📱 Отправить номер» ниже.",
    "expired": "Havola eskirgan. Chronix ilovasida qaytadan «Telegram orqali kirish» ni bosing.\n\n"
               "Ссылка устарела. Нажмите «Войти через Telegram» в приложении Chronix ещё раз.",
    "hello": "Salom! Bu Chronix ilovasiga kirish boti. Ilovada «Telegram orqali kirish» ni bosing.\n\n"
             "Здравствуйте! Это бот для входа в приложение Chronix. Нажмите «Войти через Telegram» в приложении.",
    "ok": "✅ Raqam tasdiqlandi. Chronix ilovasi yoki saytiga qayting — kirish avtomatik bo'ladi.\n\n"
          "✅ Номер подтверждён. Вернитесь в приложение или на сайт Chronix — вход выполнится автоматически.",
    "not_own": "Faqat o'zingizning raqamingizni tugma orqali yuboring.\n\n"
               "Отправьте, пожалуйста, свой номер с помощью кнопки.",
    # So'rov ochiq, lekin kontakt o'rniga matn keldi (raqamni qo'lda yozdi va h.k.) — ilovaga qaytarib
    # yubormaymiz (aks holda aylana: yangi so'rov -> yana matn), tugmani qayta ko'rsatamiz
    "use_button": "Raqamni qo'lda yozmang — pastdagi «📱 Raqamni yuborish» tugmasini bosing va «Yuborish / OK» ni "
                  "tasdiqlang. Tugma ko'rinmasa, yozish maydoni yonidagi ⌨️ belgisini bosing.\n\n"
                  "Не вводите номер вручную — нажмите кнопку «📱 Отправить номер» внизу и подтвердите. "
                  "Если кнопки не видно, нажмите значок ⌨️ рядом с полем ввода.",
    "bad_phone": "Bu raqamni qabul qilib bo'lmadi. Telegram hisobingizdagi telefon raqamini tekshiring.\n\n"
                 "Не удалось принять этот номер. Проверьте номер телефона в вашем аккаунте Telegram.",
    "linked": "✅ Telegram ulandi. Endi yangi bron, bekor qilish va vaqt o'zgarishi haqidagi xabarlar shu yerga ham "
              "keladi — telefon ekrani o'chiq bo'lsa ham.\n\n"
              "✅ Telegram подключён. Теперь уведомления о новых записях, отменах и переносах будут приходить и сюда — "
              "даже при выключенном экране.",
    "link_expired": "Ulash havolasi eskirgan. Chronix'da qaytadan «Telegram'ni ulash» ni bosing.\n\n"
                    "Ссылка устарела. Нажмите «Подключить Telegram» в Chronix ещё раз.",
    "no_request": "Kirish so'rovi topilmadi yoki eskirgan. Ilovada qaytadan «Telegram orqali kirish» ni bosing.\n\n"
                  "Запрос на вход не найден или устарел. Нажмите «Войти через Telegram» в приложении ещё раз.",
}


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_auth_db),
                  x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    s = get_settings()
    secret = s.telegram_webhook_secret.get_secret_value() if s.telegram_webhook_secret else ""
    if not secret or not x_telegram_bot_api_secret_token \
            or not hmac.compare_digest(secret, x_telegram_bot_api_secret_token):
        raise HTTPException(403, detail={"code": "forbidden", "message": "Ruxsat yo'q"})
    try:
        update = await request.json()
    except ValueError:
        return {"ok": True}
    msg = update.get("message") if isinstance(update, dict) else None
    if not isinstance(msg, dict):
        return {"ok": True}
    chat = msg.get("chat") or {}
    sender = msg.get("from") or {}
    if chat.get("type") != "private" or not isinstance(sender.get("id"), int):
        return {"ok": True}
    chat_id, user_id = chat.get("id"), sender["id"]

    contact = msg.get("contact")
    text_ = msg.get("text") or ""
    if isinstance(contact, dict):
        name = " ".join(x for x in (contact.get("first_name"), contact.get("last_name")) if x) \
            or " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x)
        result = auth_service.telegram_contact(db, user_id, contact.get("user_id"),
                                               str(contact.get("phone_number") or ""), name or "")
        markup = tg.REMOVE_KEYBOARD if result in ("ok", "no_request") else tg.CONTACT_KEYBOARD
        log.info("tg-login update: kind=contact result=%s", result)          # raqam log'ga yozilmaydi
        tg.send_message(chat_id, MSG[result], markup)
    elif text_.startswith("/start"):
        parts = text_.split(maxsplit=1)
        nonce = parts[1].strip() if len(parts) > 1 else ""
        linked = auth_service.telegram_link(db, nonce, user_id, chat_id) if 16 <= len(nonce) <= 64 else None
        if linked is not None:
            log.info("tg-login update: kind=start result=%s", "linked" if linked == "linked" else "link_expired")
            tg.send_message(chat_id, MSG["linked" if linked == "linked" else "link_expired"], tg.REMOVE_KEYBOARD)
        elif not nonce:
            tg.send_message(chat_id, MSG["hello"], tg.REMOVE_KEYBOARD)
        elif 16 <= len(nonce) <= 64 and auth_service.telegram_bind_chat(db, nonce, user_id, chat_id):
            log.info("tg-login update: kind=start result=bound")
            tg.send_message(chat_id, MSG["ask"], tg.CONTACT_KEYBOARD)
        else:
            log.info("tg-login update: kind=start result=expired")
            tg.send_message(chat_id, MSG["expired"], tg.REMOVE_KEYBOARD)
    elif auth_service.telegram_pending(db, user_id):
        log.info("tg-login update: kind=%s result=use_button", "text" if text_ else "other")
        tg.send_message(chat_id, MSG["use_button"], tg.CONTACT_KEYBOARD)
    else:
        log.info("tg-login update: kind=%s result=hello", "text" if text_ else "other")
        tg.send_message(chat_id, MSG["hello"])
    return {"ok": True}
