"""Telegram kirish botining webhooki. Telegram faqat sir sarlavha bilan chaqiradi (setWebhook secret_token).

Bot (@ChronixUzBot) — mijoz va xodimlar uchun; Super Admin boti alohida (admin_bot.py).
Bot vazifasi: ilovadan kelgan /start <nonce> dan keyin foydalanuvchining O'Z kontaktini olish — kirish uchun yoki
bron xabarlarini ulash uchun (ulashda raqam Chronix profilidagi raqam bilan solishtiriladi, sql/082).
Xodim botni ilovasiz ochib raqamini yuborsa ham ulanadi (staff_linked): raqam faol muassasa a'zosiniki bo'lishi shart.
Kontakt boshqa odamniki bo'lsa (contact.user_id != from.id) — rad etiladi.
"""
import hmac
import logging

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.api.deps import get_auth_db
from app.api.v1 import admin_bot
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
    "hello": "Salom! Bu Chronix boti.\n\n"
             "👤 Xodim yoki direktormisiz? Pastdagi «📱 Raqamni yuborish» tugmasini bosing — raqamingiz muassasangiz "
             "ro'yxatida bo'lsa, yangi bron xabarlari shu yerga keladi.\n"
             "📲 Kirish uchun Chronix ilovasi yoki saytida «Telegram orqali kirish» ni bosing.\n\n"
             "Здравствуйте! Это бот Chronix.\n\n"
             "👤 Вы сотрудник или директор? Нажмите «📱 Отправить номер» ниже — если номер есть в списке вашего заведения, "
             "уведомления о новых записях будут приходить сюда.\n"
             "📲 Для входа нажмите «Войти через Telegram» в приложении или на сайте Chronix.",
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
    "link_ask": "Chronix xabarlarini shu Telegram'ga ulash uchun raqamingizni tasdiqlang: pastdagi «📱 Raqamni yuborish» "
                "tugmasini bosing. Raqam Chronix profilingizdagi raqam bilan bir xil bo'lishi kerak.\n\n"
                "Чтобы подключить уведомления Chronix к этому Telegram, подтвердите номер: нажмите «📱 Отправить номер» "
                "ниже. Номер должен совпадать с номером в вашем профиле Chronix.",
    "mismatch": "⚠️ Telegram ulanmadi: raqamlar mos kelmadi.\n"
                "Bu Telegram raqami: {tg}\n"
                "Chronix profilidagi raqam: {expected}\n\n"
                "Nima qilish kerak:\n"
                "1. Telegram'da {expected} raqamli akkauntga o'ting.\n"
                "2. Chronix'da «Telegram'ni ulash» ni qaytadan bosing.\n\n"
                "⚠️ Telegram не подключён: номера не совпадают.\n"
                "Номер этого Telegram: {tg}\n"
                "Номер в профиле Chronix: {expected}\n\n"
                "Что делать:\n"
                "1. Перейдите в Telegram на аккаунт с номером {expected}.\n"
                "2. В Chronix снова нажмите «Подключить Telegram».",
    "mismatch_linked": "⚠️ Bu Telegram Chronix'ga ulangan, lekin raqamlar mos kelmadi.\n"
                       "Bu Telegram raqami: {tg}\n"
                       "Chronix profilidagi raqam: {expected}\n\n"
                       "Nima qilish kerak:\n"
                       "• Telegram'da {expected} raqamli akkauntga o'tib, Chronix'da «Telegram'ni ulash» ni qaytadan "
                       "bosing — xabarlar o'sha yerga ko'chadi;\n"
                       "• yoki Chronix'da «Telegram'ni uzish» ni bosing — bu yerga xabar kelmaydi.\n\n"
                       "⚠️ Этот Telegram подключён к Chronix, но номера не совпадают.\n"
                       "Номер этого Telegram: {tg}\n"
                       "Номер в профиле Chronix: {expected}\n\n"
                       "Что делать:\n"
                       "• перейдите на аккаунт с номером {expected} и снова нажмите в Chronix «Подключить Telegram» — "
                       "уведомления переедут туда;\n"
                       "• или нажмите в Chronix «Отключить Telegram» — сюда сообщения приходить не будут.",
    "linked": "✅ Raqam tasdiqlandi, Telegram ulandi. Endi yangi bron, bekor qilish va vaqt o'zgarishi haqidagi xabarlar shu yerga ham "
              "keladi — telefon ekrani o'chiq bo'lsa ham.\n\n"
              "✅ Номер подтверждён, Telegram подключён. Теперь уведомления о новых записях, отменах и переносах будут приходить и сюда — "
              "даже при выключенном экране.",
    "linked_admin": "✅ Raqam tasdiqlandi, Telegram ulandi. Endi Super Admin paneliga har bir kirish haqidagi xabar shu "
                    "yerga ham keladi.\n\n"
                    "✅ Номер подтверждён, Telegram подключён. Теперь сообщения о каждом входе в панель Super Admin "
                    "будут приходить и сюда.",
    "link_expired": "Ulash havolasi eskirgan. Chronix'da qaytadan «Telegram'ni ulash» ni bosing.\n\n"
                    "Ссылка устарела. Нажмите «Подключить Telegram» в Chronix ещё раз.",
    "staff_linked": "✅ Raqam tasdiqlandi, Telegram ulandi. Yangi bron, bekor qilish va vaqt o'zgarishi haqidagi xabarlar "
                    "shu yerga keladi.\n"
                    "📲 Kirish uchun Chronix ilovasi yoki saytida «Telegram orqali kirish» ni bosing. Parol ham ishlayveradi.\n\n"
                    "✅ Номер подтверждён, Telegram подключён. Сюда будут приходить уведомления о новых записях, отменах и "
                    "переносах.\n"
                    "📲 Для входа нажмите «Войти через Telegram» в приложении или на сайте Chronix. Пароль тоже работает.",
    "no_request": "Kirish so'rovi topilmadi yoki eskirgan. Ilovada qaytadan «Telegram orqali kirish» ni bosing.\n"
                  "Xodim bo'lsangiz: bu raqam muassasa xodimlari ro'yxatida topilmadi — direktoringiz Chronix'ga aynan shu "
                  "raqamni qo'shganini tekshiring.\n\n"
                  "Запрос на вход не найден или устарел. Нажмите «Войти через Telegram» в приложении ещё раз.\n"
                  "Если вы сотрудник: этого номера нет в списке сотрудников — проверьте, что директор добавил в Chronix "
                  "именно его.",
}


@router.post("/webhook/admin")
def admin_webhook(update: dict = Body(), x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    """Super Admin boti (app/api/v1/admin_bot.py). Har doim 200: xato bo'lsa Telegram xabarni qayta-qayta yubormasin."""
    s = get_settings()
    secret = s.superadmin_bot_webhook_secret.get_secret_value() if s.superadmin_bot_webhook_secret else ""
    if not secret or s.superadmin_bot_token is None or not x_telegram_bot_api_secret_token \
            or not hmac.compare_digest(secret.encode(), x_telegram_bot_api_secret_token.encode()):
        raise HTTPException(403, detail={"code": "forbidden", "message": "Ruxsat yo'q"})
    try:
        admin_bot.handle(update)
    except Exception:
        log.exception("Super Admin boti: xabar ishlanmadi")
    return {"ok": True}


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
        result, info = auth_service.telegram_contact(db, user_id, contact.get("user_id"),
                                                     str(contact.get("phone_number") or ""), name or "")
        markup = tg.REMOVE_KEYBOARD if result not in ("not_own", "bad_phone") else tg.CONTACT_KEYBOARD
        log.info("tg-login update: kind=contact result=%s", result)          # raqam log'ga yozilmaydi
        tg.send_message(chat_id, MSG[result].format(**info), markup)
    elif text_.startswith("/start"):
        parts = text_.split(maxsplit=1)
        nonce = parts[1].strip() if len(parts) > 1 else ""
        linked = auth_service.telegram_link_open(db, nonce, user_id, chat_id) if 16 <= len(nonce) <= 64 else None
        if linked is not None:
            log.info("tg-login update: kind=start result=%s", "link_ask" if linked == "ask" else "link_expired")
            if linked == "ask":
                tg.send_message(chat_id, MSG["link_ask"], tg.CONTACT_KEYBOARD)
            else:
                tg.send_message(chat_id, MSG["link_expired"], tg.REMOVE_KEYBOARD)
        elif not nonce:
            tg.send_message(chat_id, MSG["hello"], tg.CONTACT_KEYBOARD)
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
        tg.send_message(chat_id, MSG["hello"], tg.CONTACT_KEYBOARD)
    return {"ok": True}
