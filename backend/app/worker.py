"""Fon jarayoni: bron eslatmalari, ustaga ogohlantirishlar va push yuborish.

    python -m app.worker          # har daqiqada to'liq aylanish; yangi xabar tushsa (LISTEN) — darhol push/Telegram
    python -m app.worker --once   # bir marta (cron yoki tekshiruv uchun)

app_worker roli bilan ulanadi: jadvallarni o'qiy olmaydi, faqat eslatma va push funksiyalarini chaqiradi.
"""
import argparse
import json
import logging
import time
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import worker_session
from app.services import push

log = logging.getLogger("worker")

INTERVAL_SECONDS = 60


def expire_subscriptions() -> int:
    with worker_session() as db:
        count = db.scalar(text("SELECT app.expire_subscriptions()"))
        db.commit()
        return count


def expire_pending() -> int:
    """Salon tasdiqlamagan bronlar: muddati yoki bron vaqti o'tsa — bekor, vaqt bo'shaydi (sql/030)."""
    with worker_session() as db:
        count = db.scalar(text("SELECT app.expire_pending_appointments()"))
        db.commit()
        return count


def create_reminders() -> int:
    with worker_session() as db:
        count = db.scalar(text("SELECT app.create_due_reminders(:lead)"),
                          {"lead": get_settings().reminder_lead_minutes})
        db.commit()
        return count


def unconfirmed_text(row, minutes: int) -> str:
    return (f"⚠️ Mijoz bronni tasdiqlamadi\n\n"
            f"🏢 {row['business_name']}\n"
            f"👤 {row['client_name'] or 'Ismi kiritilmagan'}\n"
            f"📞 {row['client_phone'] or '—'}\n"
            f"🕒 {row['slot_time']}\n\n"
            f"Bron tasdiqlanganiga {minutes} daqiqa bo'ldi, mijoz «Boraman» demadi. "
            f"Iltimos, telefon qilib bog'laning.")


def unconfirmed_followups() -> int:
    """Bron tasdiqlangach mijoz N daqiqa "Boraman" demasa: mutaxassisga ilova/panel ogohlantirishi va Telegram
    (sql/072, 073). Kuzatuv Telegram'dan OLDIN alohida tranzaksiyada egallanadi — bitta bron uchun bitta xabar.
    Telegram ulanmagan yoki xato bo'lsa ham ilova/panel ogohlantirishi baribir yoziladi (egallash paytida)."""
    s = get_settings()
    with worker_session() as db:
        db.execute(text("SELECT app.close_stale_followups()"))      # bekor/ko'chirilgan/tasdiqlangan — SMS yo'q
        db.commit()
    count = 0
    while True:
        with worker_session() as db:
            row = db.execute(text("SELECT * FROM app.claim_unconfirmed(:w)"),
                             {"w": s.confirm_followup_minutes}).mappings().first()
            db.commit()
        if row is None:
            return count
        count += 1
        if s.telegram_bot_token is None:
            outcome = "telegram_off"
        elif not row["master_chat_id"]:
            outcome = "no_telegram"                 # mutaxassis Telegram'ini ulamagan
        else:
            from app.services import telegram_bot
            try:
                ok = telegram_bot.send_message(row["master_chat_id"], unconfirmed_text(row, s.confirm_followup_minutes))
            except Exception:
                log.exception("Telegram eslatma yuborilmadi, bron %s", row["appointment_id"])
                ok = False
            outcome = "tg_sent" if ok else "tg_failed"
        with worker_session() as db:
            db.execute(text("SELECT app.finish_unconfirmed(:id, :o)"), {"id": row["appointment_id"], "o": outcome})
            db.commit()


def raise_alerts() -> int:
    with worker_session() as db:
        count = db.scalar(text("SELECT app.raise_attendance_alerts(:m)"),
                          {"m": get_settings().reminder_alert_before_minutes})
        db.commit()
        return count


def scan_waitlist() -> int:
    """Kutish ro'yxati: bo'shagan vaqtlarni navbatdagilarga taklif qilish (sql/052)."""
    with worker_session() as db:
        count = db.scalar(text("SELECT app.waitlist_scan()"))
        db.commit()
        return count


def auto_messages() -> int:
    """Tug'ilgan kun, sharh so'rash, qaytarish (sql/054, 069). Bildirishnoma push bilan ketadi;
    Telegram bog'langan mijozga bot orqali ham; ilovasiz mijozga — SMS (AUTO_SMS_ENABLED va muassasa yoqqan bo'lsa)."""
    s = get_settings()
    with worker_session() as db:
        rows = db.execute(text("SELECT * FROM app.auto_messages_scan(NULL, now(), :sms)"),
                          {"sms": s.auto_sms_enabled}).mappings().all()
        db.commit()
    for r in rows:
        if r["phone"]:
            from app.services import sms
            try:
                sms.send_text(r["phone"], r["body"])
            except sms.SmsForeign:
                log.info("Avto-xabar SMS: xorijiy raqam, yuborilmadi")
            except Exception:
                log.exception("Avto-xabar SMS yuborilmadi")
        elif r["chat_id"] and s.telegram_login_enabled:
            from app.services import telegram_bot
            try:
                telegram_bot.send_message(r["chat_id"], r["title"] + "\n\n" + r["body"])
            except Exception:
                log.exception("Telegram xabari yuborilmadi")
    return len(rows)


def broadcast_telegram() -> int:
    """Ommaviy xabarlarning Telegram navbati (sql/056): bir aylanishda 50 tadan."""
    if not get_settings().telegram_login_enabled:
        return 0
    from app.services import telegram_bot
    with worker_session() as db:
        rows = db.execute(text("SELECT * FROM app.next_broadcast_telegram()")).mappings().all()
        db.commit()
    for r in rows:
        try:
            telegram_bot.send_message(r["chat_id"], f"{r['business_name']}\n\n{r['title']}\n{r['body']}")
        except Exception:
            log.exception("Telegram (ommaviy xabar) yuborilmadi")
    return len(rows)


GEO_PER_CYCLE = 15        # Nominatim: sekundiga 1 ta — bir aylanishda ~17 soniya


def resolve_locations(force: bool = False) -> int:
    """Hududiy analitika (sql/061): keshda yo'q nuqtalarni viloyat/shahar/tumanga o'giradi va yozuvlarni to'ldiradi.
    Tarmoq xatosida to'xtaydi (keyingi aylanishda qayta urinadi); nuqta umuman aniqlanmasa — 'failed' bo'lib qoladi."""
    from app.services import geo_analytics, nominatim
    if get_settings().env == "test" and not force:     # testlar tashqi xizmatga so'rov yubormasin
        return 0
    with worker_session() as db:
        pending = db.execute(text("SELECT * FROM app.geo_pending(:n)"), {"n": GEO_PER_CYCLE}).all()
    done = 0
    for lat, lng in pending:
        try:
            region, city, district = geo_analytics.resolve(float(lat), float(lng))
        except nominatim.AddressUnavailable:
            log.warning("Nominatim javob bermadi, keyingi aylanishda qayta urinamiz")
            break
        with worker_session() as db:
            db.execute(text("SELECT app.geo_resolve(CAST(:a AS numeric), CAST(:b AS numeric), :r, :c, :d)"),
                       {"a": lat, "b": lng, "r": region, "c": city, "d": district})
            db.commit()
        done += 1
    return done


def purge_events() -> int:
    """Analitika: 180 kundan eski hodisalar (sql/055)."""
    with worker_session() as db:
        count = db.scalar(text("SELECT app.purge_app_events()"))
        db.commit()
        return count


def send_pushes() -> int:
    """Har bir xabar alohida tranzaksiyada: yarim yo'lda to'xtasa, yuborilganlari qayta ketmaydi."""
    count = 0
    while True:
        with worker_session() as db:
            row = db.execute(text("SELECT * FROM app.next_push()")).mappings().first()
            if row is None:
                return count
            delivered, dead = False, []
            messages = [m for device in row["devices"] for m in push.build_messages(device, row)]
            if messages:
                try:
                    tickets = push.send(messages)
                    delivered = any(t["status"] == "ok" for t in tickets)
                    dead = list({m["to"] for m, t in zip(messages, tickets)
                                 if t.get("details", {}).get("error") == "DeviceNotRegistered"})
                    # Qabul qilinganlar: telefon tokenni rad etganini keyin receipt aytadi (check_push_receipts)
                    ok = [(t["id"], m["to"]) for m, t in zip(messages, tickets) if t.get("status") == "ok" and t.get("id")]
                    if ok:
                        db.execute(text("SELECT app.push_receipts_save(CAST(:i AS text[]), CAST(:t AS text[]))"),
                                   {"i": [i for i, _ in ok], "t": [tk for _, tk in ok]})
                except Exception:
                    log.exception("Push yuborilmadi, xabar %s", row["id"])
            db.execute(text("SELECT app.mark_pushed(:id, :d, CAST(:dead AS text[]))"),
                       {"id": row["id"], "d": delivered, "dead": dead})
            db.commit()
            count += 1


# ─── O'zi ro'yxatdan o'tgan muassasaning 5 kunlik sinovi (sql/070_business_signup.sql) ──────────
# "Kun" = TRIAL_DAY_SECONDS (sinov uchun qisqartirish mumkin). Sinov boshidan:
#   2 kun o'tgach (3-kun):  hali kirmagan bo'lsa — SMS eslatma (TRIAL_SMS_ENABLED)
#   3 kun o'tgach (4-kun):  kirmagan / bo'limlar to'ldirilmagan / ilovada ko'rinmaydi — Telegram ogohlantirishi
#   sinov tugagach (6-kun): hammasi bajarilgan — oylik obunaga; bo'lmasa muassasa o'chiriladi
# TRIAL_DRY_RUN=true (standart): hech narsa yuborilmaydi va o'chirilmaydi — faqat jurnalga "dry_run" bilan yoziladi.
_MISSING = {"logged_in": "panelga kirish", "services": "xizmatlar", "staff": "xizmat ko'rsatadigan mutaxassis",
            "hours": "ish vaqti", "location": "xaritadagi manzil", "visible": "ilovada ko'rinish"}


def _trial_mark(business_id: int, kind: str, dry: bool, details: dict) -> None:
    import json
    with worker_session() as db:
        db.execute(text("SELECT app.trial_mark(:b, :k, :d, CAST(:x AS jsonb))"),
                   {"b": business_id, "k": kind, "d": dry, "x": json.dumps(details, ensure_ascii=False)})
        db.commit()


def trial_watch() -> int:
    from datetime import datetime, timedelta, timezone
    import json

    from app.services import media, sms, telegram_bot
    s = get_settings()
    dry, day = s.trial_dry_run, timedelta(seconds=s.trial_day_seconds)
    now = datetime.now(timezone.utc)
    with worker_session() as db:
        rows = [dict(r) for r in db.execute(text("SELECT * FROM app.trial_list()")).mappings()]
    done = 0
    for r in rows:
        b, ready = r["business_id"], r["readiness"] or {}
        elapsed = now - r["trial_started_at"]
        missing = [v for k, v in _MISSING.items() if not ready.get(k)]
        # Direktor hammasini qilgan, faqat Super Admin lokatsiyani tasdiqlamagan (sql/089): ogohlantirilmaydi,
        # sinov tugasa ham o'chirilmaydi — uzaytiriladi
        waiting = bool(ready.get("logged_in") and ready.get("all_filled") and ready.get("location_pending")
                       and not ready.get("visible"))
        try:
            # 3-kun: SMS — faqat umuman kirmagan bo'lsa
            if elapsed >= 2 * day and not ready.get("logged_in") and r["sms_day3_at"] is None:
                text_ = (f"Chronix: «{r['name']}» uchun bepul sinov davom etmoqda. Panelga kiring va xizmatlarni "
                         f"qo'shing: {s.business_panel_url}")
                info = {"phone": r["owner_phone"], "sent": False}
                if not dry and s.trial_sms_enabled:
                    try:
                        sms.send_text(r["owner_phone"], text_)
                        info["sent"] = True
                    except Exception as e:                       # SmsError, chet el raqami va h.k.
                        info["error"] = str(e)[:200]
                elif not s.trial_sms_enabled:
                    info["skipped"] = "TRIAL_SMS_ENABLED=false"
                _trial_mark(b, "sms_day3", dry, info)
                done += 1
            # 4-kun: Telegram — kirmagan, bo'limlar to'liq emas yoki ilovada ko'rinmaydi
            if elapsed >= 3 * day and missing and not waiting and r["tg_day4_at"] is None:
                left = max(0, (r["trial_ends_at"] - now).days + 1)
                text_ = (f"⚠️ «{r['name']}» — bepul sinov tugashiga {left} kun qoldi.\n\n"
                         f"Muassasangiz Chronix ilovasida mijozlarga ko'rinishi uchun qo'shing: {', '.join(missing)}.\n"
                         f"Sinov oxirigacha to'ldirilmasa, muassasa avtomatik o'chiriladi.\n{s.business_panel_url}")
                info = {"chat": bool(r["owner_chat"]), "missing": missing, "sent": False}
                if not dry and r["owner_chat"]:
                    info["sent"] = telegram_bot.send_message(r["owner_chat"], text_)
                _trial_mark(b, "tg_day4", dry, info)
                done += 1
            # Sinov tugadi
            if now >= r["trial_ends_at"] and waiting:
                if not dry:
                    with worker_session() as db:
                        done += bool(db.scalar(text("SELECT app.trial_extend(:b)"), {"b": b}))
                        db.commit()
            elif now >= r["trial_ends_at"]:
                ok = bool(ready.get("logged_in") and ready.get("all_filled") and ready.get("visible"))
                if dry:
                    if r["end_dry_at"] is None:
                        _trial_mark(b, "converted" if ok else "deleted", True, {"readiness": ready, "missing": missing})
                        done += 1
                    continue
                with worker_session() as db:
                    if ok:
                        db.execute(text("SELECT app.trial_convert(:b)"), {"b": b})
                        deleted = False
                    else:
                        deleted = db.scalar(text("SELECT app.trial_delete(:b, CAST(:x AS jsonb))"),
                                            {"b": b, "x": json.dumps({"readiness": ready, "missing": missing},
                                                                     ensure_ascii=False)})
                    db.commit()
                if deleted:
                    media.delete_business_folder(b)
                    if r["owner_chat"]:
                        telegram_bot.send_message(r["owner_chat"], f"«{r['name']}» bepul sinov muddati tugadi va "
                                                  "talablar bajarilmagani uchun o'chirildi. Qayta ro'yxatdan o'tishingiz "
                                                  f"mumkin: {s.business_panel_url}")
                elif ok and r["owner_chat"]:
                    telegram_bot.send_message(r["owner_chat"], f"🎉 «{r['name']}» sinovdan muvaffaqiyatli o'tdi! "
                                              f"Endi oylik obuna amal qiladi — to'lovni panelning «Obuna» bo'limida "
                                              f"qilishingiz mumkin.\n{s.business_panel_url}")
                done += 1
        except Exception:
            log.exception("Sinov tekshiruvi xatosi: muassasa %s", b)
    return done


# ─── Xodim va mas'ullarga bron xabarining Telegram nusxasi (sql/078, 088, 090) ─────────────────────────────────────────
# Push ekran o'chiq/fon holatida kelmasligi mumkin (Android'da FCM ulanmaguncha umuman kelmaydi);
# Telegram ilovasining o'z push'i bor — xodim Telegram'ini ulagan bo'lsa xabar baribir yetadi.
# Vaqtinchalik xatoda keyingi urinishgacha soniyalar; ro'yxat tugasa — "yuborilmadi"
TELEGRAM_RETRY_SECONDS = (30, 60, 180, 600)
_STAFF_ICON = {"booking_new": "🆕", "booking_cancelled": "❌", "booking_moved": "🔁", "client_arrived": "✅"}


def staff_booking_text(row) -> str:
    lines = [f"{_STAFF_ICON.get(row['type'], '🔔')} {row['title']}", "", f"🏢 {row['business_name']}"]
    if row["staff_name"]:
        lines.append(f"🧑‍💼 Xodim: {row['staff_name']}")
    lines.append(f"👤 Mijoz: {row['client_name'] or 'Ismi kiritilmagan'}")
    if row["client_phone"]:
        lines.append(f"📞 {row['client_phone']}")
    if row["services"]:
        lines.append(f"📋 {row['services']}")
    label = "Bron vaqti: " if row["type"] == "client_arrived" else ""      # kelgan vaqti sarlavhada — adashtirmasin
    lines.append(f"🕒 {label}{row['slot_time'] or row['body']}")
    return "\n".join([*lines, "", f"Chronix ilovasi yoki {_panel_host()} da ko'ring."])


def _panel_host() -> str:
    """Xodim paneli (ega.* — faqat Super Admin, xodim u yerga kira olmaydi)."""
    return get_settings().business_panel_url.removeprefix("https://").removeprefix("http://").rstrip("/")


def send_staff_telegram() -> int:
    """Har bir xabar avval egallanadi (alohida tranzaksiya), keyin yuboriladi: yetgani ikkinchi marta ketmaydi.
    Vaqtinchalik xatoda qayta uriniladi. Telegram ishlamayotgan bo'lsa shu aylanish to'xtaydi: qolganlari keyingisida —
    har biri uchun 10 soniya kutib, eslatma va push'larni ushlab turmasin. Ilova xabari allaqachon yozilgan."""
    from app.services import telegram_bot
    s = get_settings()
    count = 0
    while True:
        with worker_session() as db:
            row = db.execute(text("SELECT * FROM app.claim_staff_telegram()")).mappings().first()
            db.commit()
        if row is None:
            return count
        count += 1
        retry_after = None
        if not row["chat_id"] or s.telegram_bot_token is None:
            status = "skipped"
        else:
            try:
                ok = telegram_bot.send_message(row["chat_id"], staff_booking_text(row), raise_blocked=True)
                status = "sent" if ok else "retry"
            except telegram_bot.TelegramBlocked:
                status = "blocked"
            except Exception:
                log.exception("Bron xabari Telegram'ga yuborilmadi, xabar %s", row["id"])
                status = "retry"
            if status == "retry":
                if row["tries"] <= len(TELEGRAM_RETRY_SECONDS):
                    retry_after = TELEGRAM_RETRY_SECONDS[row["tries"] - 1]
                else:
                    status = "failed"
        with worker_session() as db:
            db.execute(text("SELECT app.staff_telegram_done(:i, :s, :r, :p)"),
                       {"i": row["id"], "s": status, "r": retry_after, "p": bool(row["client_phone"])})
            db.commit()
        if status in ("retry", "failed"):
            return count


def superadmin_login_text(row) -> str:
    d = row["data"] or {}
    at = row["created_at"].astimezone(ZoneInfo("Asia/Tashkent"))
    lines = ["🔐 Chronix Super Admin paneliga kirildi", "", f"🕒 {at:%d.%m.%Y %H:%M} (Toshkent)"]
    if d.get("device"):
        lines.append(f"💻 {d['device']}")
    if d.get("ip"):
        lines.append(f"🌐 IP: {d['ip']}")
    if d.get("code_to"):
        lines.append(f"📱 Kod yuborilgan raqam: {d['code_to']}")
    return "\n".join([*lines, "", "Agar bu siz bo'lmasangiz — parolni darhol almashtiring."])


def send_superadmin_logins() -> int:
    """Super Admin kirishi haqida xabar — bog'langan hamma raqam Telegram'iga (sql/083, 087). Har raqam natijasi
    (yetdi / bot bloklangan / ulanmagan / qayta uriniladi / yuborilmadi) yozuvga qo'shiladi: panelda ko'rinadi.
    Yetgan raqamga qayta yuborilmaydi. Kirishning o'zi buni kutmaydi."""
    from app.services import telegram_bot
    from app.services.auth_service import mask_phone, superadmin_extra_phones
    count = 0
    while True:
        with worker_session() as db:
            row = db.execute(text("SELECT * FROM app.claim_superadmin_login()")).mappings().first()
            targets = [] if row is None else db.execute(
                text("SELECT phone, status, chat_id FROM app.superadmin_login_targets(:u, :p)"),
                {"u": row["user_id"], "p": superadmin_extra_phones()}).mappings().all()
            db.commit()
        if row is None:
            return count
        count += 1
        tries = int(row["data"].get("tries") or 1)
        delivered = {r["phone"] for r in row["data"].get("telegram") or [] if r["status"] == "sent"}
        retry_after = TELEGRAM_RETRY_SECONDS[tries - 1] if tries <= len(TELEGRAM_RETRY_SECONDS) else None
        results = []
        for target in targets:
            phone, status = mask_phone(target["phone"]), target["status"]
            if phone in delivered:
                status = "sent"
            elif target["chat_id"] is not None:
                try:
                    ok = telegram_bot.send_message(target["chat_id"], superadmin_login_text(row), raise_blocked=True)
                    status = "sent" if ok else "retry"
                except telegram_bot.TelegramBlocked:
                    status = "blocked"
                except Exception:                              # bitta raqamdagi xato ikkinchisini to'xtatmasin
                    log.exception("Super Admin kirish xabari yuborilmadi")
                    status = "retry"
                if status == "retry" and retry_after is None:
                    status = "failed"
            results.append({"phone": phone, "status": status})
        again = any(r["status"] == "retry" for r in results)
        with worker_session() as db:
            db.execute(text("SELECT app.superadmin_login_sent(:i, CAST(:r AS jsonb), :s)"),
                       {"i": row["id"], "r": json.dumps(results), "s": retry_after if again else None})
            db.commit()
        log.info("Super Admin kirish xabari #%s (%s-urinish): %s", row["id"], tries, [r["status"] for r in results])


def send_superadmin_bot() -> int:
    """Super Admin boti (sql/093): yangi ariza/lokatsiya — hamma bog'langan raqamga; saytda yoki boshqa telefonda ko'rib
    chiqilgani — o'sha xabarning o'zida natija bilan (tugmalari olinadi)."""
    from app.services import admin_bot_texts as texts
    from app.services import telegram_bot
    from app.services.auth_service import superadmin_extra_phones
    if get_settings().superadmin_bot_token is None:
        return 0
    with worker_session() as db:
        due = db.execute(text("SELECT * FROM app.superadmin_bot_due(:p)"), {"p": superadmin_extra_phones()}).mappings().all()
        db.commit()
    for row in due:
        body, buttons = texts.notice(row["kind"], row["ref_id"], row["data"])
        try:
            sent = telegram_bot._call("sendMessage", {"chat_id": row["chat_id"], "text": body, "parse_mode": "HTML",
                                                      "reply_markup": {"inline_keyboard": buttons}}, admin=True)
            message_id = sent["message_id"]
        except telegram_bot.TelegramBlocked:
            message_id = None
        except Exception as e:                                # tarmoq uzilsa navbat keyinroq qayta uradi (sql/093)
            log.warning("Super Admin boti: xabar #%s ketmadi: %s", row["id"], e)
            continue
        with worker_session() as db:
            db.execute(text("SELECT app.superadmin_bot_sent(:i, :m, :b)"), {"i": row["id"], "m": message_id, "b": body})
            db.commit()
    with worker_session() as db:
        closed = db.execute(text("SELECT * FROM app.superadmin_bot_closed()")).mappings().all()
        db.commit()
    for row in closed:
        try:
            telegram_bot._call("editMessageText", {
                "chat_id": row["chat_id"], "message_id": row["message_id"], "parse_mode": "HTML",
                "text": f"{row['body']}\n\n{texts.outcome(row['outcome'], row['reason'])}"}, admin=True)
        except Exception as e:                                # xabar o'chirilgan yoki matn o'sha-o'sha — muhim emas
            log.info("Super Admin boti: xabar yangilanmadi: %s", e)
    return len(due) + len(closed)


def purge_auth() -> int:
    """Eskirgan kirish tokenlari va SMS kodlari (sql/098)."""
    with worker_session() as db:
        count = db.scalar(text("SELECT app.purge_auth_leftovers()"))
        db.commit()
    return count

def subscription_alerts() -> int:
    """Obuna 3 kun ichida tugaydi / tugadi va muassasa yashirildi — Super Admin botiga bitta xabar (sql/098).
    Hech bir chatga ketmasa belgilanmaydi: keyingi aylanishda qayta urinadi."""
    from html import escape

    from app.services import telegram_bot
    from app.services.auth_service import superadmin_extra_phones
    if get_settings().superadmin_bot_token is None:
        return 0
    with worker_session() as db:
        due = db.execute(text("SELECT * FROM app.subscription_alerts_due()")).mappings().all()
        chats = [r[0] for r in db.execute(text("SELECT chat_id FROM app.superadmin_bot_chats(:p)"),
                                          {"p": superadmin_extra_phones()})]
        db.commit()
    if not due or not chats:
        return 0
    tz = ZoneInfo("Asia/Tashkent")

    def line(r) -> str:
        when = r["ends_at"].astimezone(tz).strftime("%d.%m %H:%M")
        phone = f" · {r['owner_phone']}" if r["owner_phone"] else ""
        return f"• <b>{escape(r['name'])}</b> (#{r['business_id']}) — {when}{escape(phone)}"
    expired = [line(r) for r in due if r["stage"] == "expired"]
    soon = [line(r) for r in due if r["stage"] == "soon"]
    parts = []
    if expired:
        parts.append("⛔️ <b>Obunasi tugadi</b> — ilova, sayt va xaritadan yashirildi, bron qabul qilinmaydi:\n" + "\n".join(expired))
    if soon:
        parts.append("⏳ <b>Obuna 3 kun ichida tugaydi</b>:\n" + "\n".join(soon))
    body = "\n\n".join(parts) + "\n\nUzaytirish: panel → Muassasalar → Obuna."
    delivered = 0
    for chat in chats:
        try:
            telegram_bot._call("sendMessage", {"chat_id": chat, "text": body[:4000], "parse_mode": "HTML"}, admin=True)
            delivered += 1
        except Exception as e:                                    # bloklangan yoki tarmoq — boshqa chatlarga baribir
            log.warning("Obuna ogohlantirishi chat %s ga ketmadi: %s", chat, e)
    if delivered:
        with worker_session() as db:
            db.execute(text("SELECT app.subscription_alerts_sent(:b, :e, :s)"),
                       {"b": [r["business_id"] for r in due], "e": [r["ends_at"] for r in due],
                        "s": [r["stage"] for r in due]})
            db.commit()
    return len(due) if delivered else 0


# ─── 2 oy faolsizlik: ogohlantirish va tozalash (sql/099) ────────────────────────────────────────────────
INACTIVITY_EVERY_SECONDS = 1800
_inactivity_last = 0.0


def _admin_bot_broadcast(body: str) -> None:
    from app.services import telegram_bot
    from app.services.auth_service import superadmin_extra_phones
    if get_settings().superadmin_bot_token is None:
        return
    with worker_session() as db:
        chats = [r[0] for r in db.execute(text("SELECT chat_id FROM app.superadmin_bot_chats(:p)"),
                                          {"p": superadmin_extra_phones()})]
        db.commit()
    for chat in chats:
        try:
            telegram_bot._call("sendMessage", {"chat_id": chat, "text": body[:4000], "parse_mode": "HTML"}, admin=True)
        except Exception as e:
            log.warning("Faolsizlik hisoboti chat %s ga ketmadi: %s", chat, e)


# ─── Yordam boti: yangi murojaat -> Super Admin Telegram'i (sql/104) ─────────────────────────────────────
SUPPORT_CATEGORIES = {"map": "Xarita / joylashuv", "password": "Parol", "signup": "Ro'yxatdan o'tish",
                      "push": "Bildirishnomalar", "booking": "Bron", "payment": "To'lov", "account": "Hisob / kirish",
                      "feature": "Yangi funksiya taklifi", "other": "Boshqa"}
SUPPORT_PLATFORMS = {"web": "chronix.uz sayti", "android": "Android ilova", "ios": "iOS ilova", "panel": "Veb-panel"}


def support_notice_text(row) -> str:
    from html import escape
    parts = [f"🆘 <b>Yangi murojaat #{row['id']}</b>", "Mana shunday muammo:",
             f"<blockquote>{escape(row['message'][:1500])}</blockquote>",
             f"👤 {escape(row['who'] or '-')}",
             *([f"📞 Bog'lanish: {escape(row['contact'])}"] if row.get("contact") else []),
             *([f"🔎 Muammo shu akkaunt haqida: {escape(row['about'])}"] if row.get("about") else []),
             f"📱 {SUPPORT_PLATFORMS.get(row['platform'], row['platform'])}"
             + (f" · v{escape(row['app_version'])}" if row["app_version"] else "")
             + (f" · {escape(row['device'])}" if row["device"] else ""),
             f"🗂 {SUPPORT_CATEGORIES.get(row['category'], row['category'])}"
             + (f" · ekran: {escape(row['screen'])}" if row["screen"] else ""),
             "Ko'rib chiqish: Super Admin panel → Murojaatlar"]
    return "\n".join(parts)


def send_support_telegram() -> int:
    """Yangi murojaatlar Super Admin botiga. Tarmoq uzilsa belgilanmaydi — keyingi aylanishda qayta uriniladi."""
    from app.services import telegram_bot
    from app.services.auth_service import superadmin_extra_phones
    if get_settings().superadmin_bot_token is None:
        return 0
    with worker_session() as db:
        due = db.execute(text("SELECT * FROM app.support_tg_due()")).mappings().all()
        chats = [r[0] for r in db.execute(text("SELECT chat_id FROM app.superadmin_bot_chats(:p)"),
                                          {"p": superadmin_extra_phones()})] if due else []
        db.commit()
    sent: list[int] = []
    for row in due:
        ok = True
        for chat in chats:
            try:
                telegram_bot._call("sendMessage", {"chat_id": chat, "text": support_notice_text(row), "parse_mode": "HTML"},
                                   admin=True)
            except telegram_bot.TelegramBlocked:
                continue                                        # bu admin botni to'sgan — boshqalarga ketaveradi
            except Exception as e:
                log.warning("Murojaat #%s Telegram'ga ketmadi: %s", row["id"], e)
                ok = False
        if ok:
            sent.append(row["id"])
    if sent:
        with worker_session() as db:
            db.execute(text("SELECT app.support_tg_sent(:i)"), {"i": sent})
            db.commit()
    return len(sent)


def inactivity(force: bool = False) -> dict:
    """60 kun kirilmagan muassasa (tarmoq) va hisoblar: avval ogohlantirish, 7 kun o'tib hali ham kirilmasa — o'chirish.
    Har bir o'chirish SQL ichida qayta tekshiriladi (oxirgi lahzada kirgan bo'lsa — tegilmaydi)."""
    from html import escape

    from app.services import media, telegram_bot
    global _inactivity_last
    if not force and time.monotonic() - _inactivity_last < INACTIVITY_EVERY_SECONDS and _inactivity_last:
        return {}
    _inactivity_last = time.monotonic()
    s = get_settings()
    days, grace = s.inactivity_days, s.inactivity_grace_days
    with worker_session() as db:
        bizs = [dict(r) for r in db.execute(text("SELECT * FROM app.inactive_businesses(:d, :g)"),
                                            {"d": days, "g": grace}).mappings()]
        users = [dict(r) for r in db.execute(text("SELECT * FROM app.inactive_users(:d, :g)"),
                                             {"d": days, "g": grace}).mappings()]
        db.commit()
    out = {"business_warned": 0, "business_purged": 0, "user_warned": 0, "user_purged": 0}
    sa_lines: list[str] = []                   # Super Admin botiga bitta umumiy hisobot
    # Muassasa qoidasi ostidagi (ogohlantirilayotgan/o'chirilayotgan) tarmoq xodimlari alohida xabar olmaydi
    chain_ids = {i for b in bizs for i in [b["business_id"], *(b["branch_ids"] or [])]}

    def tg(chat, body):
        if chat:
            telegram_bot.send_message(chat, body)

    for b in bizs:
        try:
            people = b["people"] or []
            if b["stage"] == "purge":
                if not s.inactivity_purge_enabled:
                    continue
                with worker_session() as db:
                    ids = db.scalar(text("SELECT app.purge_business(:b, :d, :g)"), {"b": b["business_id"], "d": days, "g": grace})
                    db.commit()
                if not ids:
                    continue                    # oxirgi lahzada kimdir kirdi — tegilmadi
                for i in ids:
                    media.delete_business_folder(i)
                out["business_purged"] += 1
                body = (f"🗑 «{b['name']}» — {days} kundan beri hech kim kirmagani va ogohlantirishdan keyin ham "
                        f"{grace} kun ichida kirilmagani uchun muassasa barcha ma'lumotlari bilan Chronix'dan o'chirildi.")
                for p_ in people:              # direktor va xodimlar (o'z Telegramiga)
                    tg(p_.get("chat_id"), body)
                sa_lines.append(f"🗑 Muassasa o'chirildi: <b>{escape(b['name'])}</b> (#{b['business_id']}"
                                f"{', filiallar: ' + str(len(ids) - 1) if len(ids) > 1 else ''}), odamlar: {len(people)}")
            else:
                body = (f"⚠️ «{b['name']}» — Chronix'da {days} kundan beri na direktor, na xodimlar kirmagan.\n\n"
                        f"{grace} kun ichida panel yoki ilovaga kirilmasa, muassasa barcha ma'lumotlari (bronlar, kassa, "
                        f"xodimlar, rasmlar) bilan butunlay o'chiriladi.\nSaqlab qolish uchun kiring: {s.business_panel_url}")
                with worker_session() as db:
                    db.execute(text("SELECT app.inactivity_warn_business(:b, :t)"), {"b": b["business_id"], "t": body})
                    db.commit()
                for p_ in people:
                    tg(p_.get("chat_id"), body)
                out["business_warned"] += 1
                sa_lines.append(f"⚠️ Muassasa ogohlantirildi: <b>{escape(b['name'])}</b> (#{b['business_id']}) — "
                                f"{grace} kun ichida kirilmasa o'chiriladi")
        except Exception:
            log.exception("Faolsizlik: muassasa %s", b["business_id"])

    for u in users:
        try:
            name = u["full_name"] or "Ismsiz"
            who = f"{name} ({u['phone']})"
            jobs = u["directors"] or []        # xodim bo'lsa: ishlaydigan muassasalari va ularning direktorlari
            if jobs and all(j["business_id"] in chain_ids for j in jobs):
                continue
            where = ", ".join(f"«{j['business']}»" for j in jobs)
            kind = f"xodim, {where}" if jobs else "mijoz"
            if u["stage"] == "purge":
                if not s.inactivity_purge_enabled:
                    continue
                with worker_session() as db:
                    ok = db.scalar(text("SELECT app.purge_inactive_user(:u, :d, :g)"), {"u": u["user_id"], "d": days, "g": grace})
                    db.commit()
                if not ok:
                    continue
                out["user_purged"] += 1
                tg(u["chat_id"], f"🗑 Chronix hisobingizga {days + grace} kundan beri kirilmagani uchun hisobingiz va "
                                 f"shaxsiy ma'lumotlaringiz o'chirildi. Xohlasangiz, qaytadan ro'yxatdan o'tishingiz mumkin: {s.site_url}")
                for j in jobs:
                    tg(j.get("chat_id"), f"🗑 «{j['business']}» xodimi {who} {days + grace} kun kirmagani uchun Chronix "
                                         f"hisobi o'chirildi. Kerak bo'lsa, panelda qayta qo'shishingiz mumkin.")
                sa_lines.append(f"🗑 Hisob o'chirildi: {escape(who)} — {escape(kind)}")
            else:
                body = (f"⚠️ Chronix hisobingizga {days} kundan beri kirilmagan. {grace} kun ichida kirmasangiz, hisobingiz "
                        f"va shaxsiy ma'lumotlaringiz o'chiriladi.\nSaqlab qolish uchun ilovani oching yoki kiring: "
                        f"{s.business_panel_url if jobs else s.site_url}")
                with worker_session() as db:
                    db.execute(text("SELECT app.inactivity_warn_user(:u, :t)"), {"u": u["user_id"], "t": body})
                    db.commit()
                tg(u["chat_id"], body)
                for j in jobs:
                    tg(j.get("chat_id"), f"⚠️ «{j['business']}» xodimi {who} {days} kundan beri Chronix'ga kirmagan. "
                                         f"{grace} kun ichida kirmasa, hisobi o'chiriladi.")
                out["user_warned"] += 1
                sa_lines.append(f"⚠️ Hisob ogohlantirildi: {escape(who)} — {escape(kind)}")
        except Exception:
            log.exception("Faolsizlik: hisob %s", u["user_id"])

    if sa_lines:
        for i in range(0, len(sa_lines), 40):  # Telegram 4096 belgi — bo'laklab
            _admin_bot_broadcast("<b>Faolsizlik nazorati</b>\n\n" + "\n".join(sa_lines[i:i + 40]))
    return out


def check_push_receipts() -> int:
    """Expo receipt'lari: DeviceNotRegistered bo'lgan tokenlar o'chiriladi. Qaytaradi: o'chirilgan tokenlar soni."""
    with worker_session() as db:
        rows = db.execute(text("SELECT ticket_id, token FROM app.push_receipts_due(1000)")).all()
        if not rows:
            return 0
        try:
            got = push.receipts([r.ticket_id for r in rows])
        except Exception:
            log.exception("Push receipt'lari olinmadi")
            return 0
        dead = list({r.token for r in rows
                     if (got.get(r.ticket_id) or {}).get("details", {}).get("error") == "DeviceNotRegistered"})
        done = [r.ticket_id for r in rows if r.ticket_id in got]   # tayyor bo'lmagani keyingi aylanishda (24 soatgacha)
        db.execute(text("SELECT app.push_receipts_done(CAST(:i AS text[]), CAST(:d AS text[]))"), {"i": done, "d": dead})
        db.commit()
        return len(dead)


def run_once() -> dict:
    expired = expire_subscriptions()
    auto_cancelled = expire_pending()      # eslatmadan oldin: bekor bo'lgan bronga eslatma ketmasin
    reminders = create_reminders()
    unconfirmed = unconfirmed_followups()  # pushdan oldin: ogohlantirish shu aylanishda ketsin
    waitlist = scan_waitlist()            # pushdan oldin: taklif xabari shu aylanishda ketsin
    auto = auto_messages()
    trials = trial_watch()
    purge_events()
    purge_auth()
    resolve_locations()
    broadcast_telegram()
    pushes = send_pushes()                 # yetkazilmagan eslatma shu aylanishda ogohlantirishga aylansin
    dead_tokens = check_push_receipts()
    support_tg = send_support_telegram()
    alerts = raise_alerts()
    telegram = send_staff_telegram()
    logins = send_superadmin_logins()
    subs = subscription_alerts()
    inactive = inactivity()
    return {"inactivity": inactive, "superadmin_bot": send_superadmin_bot(), "superadmin_logins": logins, "subscription_alerts": subs, "staff_telegram": telegram, "expired": expired, "auto_cancelled": auto_cancelled, "reminders": reminders, "waitlist": waitlist, "auto": auto, "trials": trials, "alerts": alerts,
            "unconfirmed": unconfirmed, "dead_tokens": dead_tokens, "support_telegram": support_tg,
            "pushes": pushes + send_pushes()}


def deliver_now() -> dict:
    """Tezkor yo'l: yangi xabar tushdi — push va xodim Telegram'i darhol (to'liq aylanishni kutmasdan)."""
    return {"superadmin_bot": send_superadmin_bot(), "superadmin_logins": send_superadmin_logins(), "pushes": send_pushes(),
            "staff_telegram": send_staff_telegram(), "support_telegram": send_support_telegram()}


def _listener():
    """LISTEN chronix_notify (sql/078). Ulanib bo'lmasa None — worker oddiy 60 soniyalik rejimda ishlaydi."""
    try:
        import psycopg
        from sqlalchemy.engine import make_url
        url = make_url(get_settings().worker_database_url).set(drivername="postgresql")
        conn = psycopg.connect(url.render_as_string(hide_password=False), autocommit=True)
        conn.execute("LISTEN chronix_notify")
        return conn
    except Exception:
        log.exception("LISTEN ulanmadi — xabarlar 60 soniyalik aylanishda yuboriladi")
        return None


def _wait(conn, seconds: float):
    """Signal kelguncha yoki vaqt tugaguncha kutadi. Qaytaradi: (signal keldimi, ulanish)."""
    if conn is None:
        time.sleep(seconds)
        return False, _listener()
    try:
        got = any(True for _ in conn.notifies(timeout=seconds, stop_after=1))
        return got, conn
    except Exception:
        log.warning("LISTEN ulanishi uzildi — qayta ulanadi")
        try:
            conn.close()
        except Exception:
            pass
        time.sleep(min(seconds, 5))
        return False, _listener()


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    if parser.parse_args().once:
        print(run_once())
        return
    conn = _listener()
    next_full = 0.0
    while True:
        try:
            if time.monotonic() >= next_full:
                next_full = time.monotonic() + INTERVAL_SECONDS
                result = run_once()
            else:
                result = deliver_now()
            if any(result.values()):
                log.info("%s", result)
        except Exception:
            log.exception("Worker xatosi")             # baza vaqtincha o'chsa ham jarayon to'xtamasin
        got, conn = _wait(conn, max(0.5, next_full - time.monotonic()))
        if got:
            time.sleep(0.3)                             # bir tranzaksiyadagi bir nechta xabar birga ketsin


if __name__ == "__main__":
    main()
