"""Super Admin Telegram boti: panel bo'limlari tugma ko'rinishida (sql/093_superadmin_bot.sql).

Bot alohida qoida yozmaydi: ro'yxat va amallar panel endpointlarining aynan o'sha funksiyalari orqali bajariladi —
saytdagi va botdagi natija bir xil. Har xabarda raqam ruxsati qayta tekshiriladi (app.superadmin_bot_session).
Botda ataylab yo'q, faqat saytda: muassasani o'chirish, direktor va parolni almashtirish, narx va sayt sozlamalarini
o'zgartirish. Bu yerda parol so'ralmaydi, telefon begona qo'lga tushsa qaytarib bo'lmaydigan ish qilinmasin.
"""
import json
import logging
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.v1 import analytics, login_alerts, onboarding, site, superadmin
from app.core import security
from app.core.config import get_settings
from app.models import User
from app.db.session import api_session, auth_session
from app.schemas import BusinessStatusIn, StatusIn, SubscriptionRenew, SubscriptionUpdate
from app.schemas.catalog import LocationRejectIn
from app.schemas.onboarding import SignupApproveIn, SignupRejectIn
from app.services import admin_bot_texts as tx
from app.services import audit
from app.services import telegram_bot as tg
from app.services.admin_bot_texts import btn, dt, esc
from app.services.auth_service import mask_phone, superadmin_extra_phones

log = logging.getLogger("telegram")
PAGE = 8
LIMIT = 3900                                       # Telegram xabari 4096 belgidan oshmaydi

# Doimiy tugmalar: panel chap menyusi bilan bir xil bo'limlar
MENU = [["📝 Arizalar", "📍 Lokatsiyalar"], ["⏳ Sinovdagilar", "🏢 Muassasalar"], ["💳 Obunalar", "👥 Direktorlar"],
        ["📊 Statistika", "📈 Analitika"], ["🔐 Panelga kirishlar", "📜 Audit jurnali"],
        ["💰 Narxlar", "🗂 Muassasa turlari"], ["🌐 Sayt sozlamalari", "🤖 Bot adminlari"]]
SECTIONS = {"📝 Arizalar": "sg:l", "📍 Lokatsiyalar": "lc:l", "⏳ Sinovdagilar": "tr:l", "🏢 Muassasalar": "bz:l:0:0",
            "💳 Obunalar": "ob:l:0", "👥 Direktorlar": "us:l:0", "📊 Statistika": "st", "📈 Analitika": "an",
            "🔐 Panelga kirishlar": "lg", "📜 Audit jurnali": "au:0", "💰 Narxlar": "pr", "🗂 Muassasa turlari": "ty",
            "🌐 Sayt sozlamalari": "si", "🤖 Bot adminlari": "ad"}
KEYBOARD = {"keyboard": [[{"text": t} for t in row] for row in MENU], "resize_keyboard": True, "is_persistent": True}
CONTACT = {"keyboard": [[{"text": "📱 Raqamni yuborish", "request_contact": True}]], "resize_keyboard": True,
           "one_time_keyboard": True}
REASONS = {"1": "Ma'lumotlar to'liq emas", "2": "Telefon raqami javob bermadi", "3": "Muassasa tasdiqlanmadi"}
LOC_REASONS = {"1": "Joy xaritada noto'g'ri belgilangan", "2": "Manzil to'liq yozilmagan", "3": "Manzil va xaritadagi joy mos emas"}
STATUS = {"active": "🟢 Faol", "pending": "🟡 Ariza", "blocked": "🔴 Bloklangan"}
ACTIONS = {"create": "yaratdi", "update": "o'zgartirdi", "delete": "o'chirdi", "renew": "uzaytirdi", "block": "blokladi",
           "unblock": "blokdan chiqardi", "cancel": "bekor qildi", "approve": "tasdiqladi", "reject": "rad etdi",
           "submit": "tasdiqqa yubordi", "refund": "qaytardi", "accept": "qabul qildi", "pay": "to'ladi",
           "password_set": "parol berdi", "password_self": "o'z parolini almashtirdi", "password_viewed": "parolni ko'rdi",
           "discount": "chegirmani o'zgartirdi", "link": "uladi", "unlink": "uzdi", "bot": "botdan bajardi",
           "reschedule": "ko'chirdi", "status": "holatini o'zgartirdi", "toggle": "yoqdi/o'chirdi"}
ENTITIES = {"appointment": "Bron", "business": "Muassasa", "subscription": "Obuna", "module": "Modul", "user": "Foydalanuvchi",
            "member": "Xodim", "payment": "To'lov", "expense": "Xarajat", "payroll": "Oylik", "product": "Mahsulot",
            "stock": "Ombor", "service": "Xizmat", "client": "Mijoz", "password": "Parol", "location": "Lokatsiya",
            "superadmin_bot": "Super Admin boti", "security": "Xavfsizlik", "schedule": "Ish jadvali"}


class Deny(Exception):
    """Foydalanuvchiga ko'rsatiladigan sabab."""


# ─── Telegram ───────────────────────────────────────────────────────────────
def _tg(method: str, payload: dict) -> dict | None:
    try:
        return tg._call(method, payload, admin=True)
    except tg.TelegramError as e:
        if "message is not modified" not in str(e):
            log.warning("Super Admin boti: %s", e)
        return None


def _cut(body: str) -> str:
    """Uzun ro'yxat qator bo'yicha kesiladi: teg o'rtasidan uzilsa Telegram xabarni rad etadi."""
    if len(body) <= LIMIT:
        return body
    return body[:LIMIT].rsplit("\n", 1)[0] + "\n…"


def send(chat: int, body: str, inline: list | None = None, keyboard: dict | None = None) -> None:
    p: dict = {"chat_id": chat, "text": _cut(body), "parse_mode": "HTML", "disable_web_page_preview": True}
    if inline:
        p["reply_markup"] = {"inline_keyboard": inline}
    elif keyboard:
        p["reply_markup"] = keyboard
    _tg("sendMessage", p)


def edit(chat: int, message: int, body: str, inline: list | None = None) -> None:
    _tg("editMessageText", {"chat_id": chat, "message_id": message, "text": _cut(body), "parse_mode": "HTML",
                            "disable_web_page_preview": True, "reply_markup": {"inline_keyboard": inline or []}})


# ─── Kirish ─────────────────────────────────────────────────────────────────
def _session(tg_user: int):
    with auth_session() as db:
        return db.execute(text("SELECT user_id, phone, state FROM app.superadmin_bot_session(:t, :p)"),
                          {"t": tg_user, "p": superadmin_extra_phones()}).mappings().first()


def _admins() -> list:
    with auth_session() as db:
        return list(db.execute(text("SELECT * FROM app.superadmin_bot_list(:p)"), {"p": superadmin_extra_phones()}).mappings())


def _set_state(tg_user: int, state: dict | None) -> None:
    with auth_session() as db:
        db.execute(text("SELECT app.superadmin_bot_state(:t, CAST(:s AS jsonb))"),
                   {"t": tg_user, "s": json.dumps(state) if state else None})
        db.commit()


def _unlink(tg_user: int, by: int) -> bool:
    with auth_session() as db:
        ok = db.scalar(text("SELECT app.superadmin_bot_unlink(:t, :b)"), {"t": tg_user, "b": by})
        db.commit()
    return bool(ok)


def _contact(chat: int, sender: dict, contact: dict) -> None:
    if contact.get("user_id") != sender["id"]:               # boshqa odamning kontakti: raqam egasi isbotlanmagan
        return send(chat, "Faqat o'zingizning raqamingizni pastdagi tugma orqali yuboring.", keyboard=CONTACT)
    try:
        phone = security.normalize_phone(str(contact.get("phone_number") or ""))
    except ValueError:
        phone = ""
    name = " ".join(x for x in (sender.get("first_name"), sender.get("last_name")) if x)
    others = _admins()
    with auth_session() as db:
        uid = db.scalar(text("SELECT app.superadmin_bot_link(:t, :c, :ph, :n, :p)"),
                        {"t": sender["id"], "c": chat, "ph": phone, "n": name, "p": superadmin_extra_phones()}) if phone else None
        db.commit()
    log.info("Super Admin boti: kontakt, ruxsat=%s", uid is not None)      # raqam logga yozilmaydi
    if uid is None:
        return send(chat, "⛔️ Bu raqam Super Admin raqamlari ro'yxatida yo'q. Bot faqat Chronix Super Adminlari uchun.",
                    keyboard=tg.REMOVE_KEYBOARD)
    send(chat, f"✅ Raqam tasdiqlandi: {esc(phone)}\n\nBo'limlar pastdagi tugmalarda. Yangi ariza va lokatsiyalar shu yerga "
               "o'zi keladi, ularni shu yerda ham, saytda ham tasdiqlash mumkin.", keyboard=KEYBOARD)
    for a in others:
        if a["tg_user_id"] != sender["id"]:
            send(a["chat_id"], f"🔐 Super Admin botiga Telegram ulandi: {esc(mask_phone(phone))} ({esc(name)}).\n"
                               "Bu siz bilgan odam bo'lmasa — «🤖 Bot adminlari» dan uzing.")


def handle(update: dict) -> None:
    cq, msg = update.get("callback_query"), update.get("message")
    src = cq or msg
    if not isinstance(src, dict):
        return
    sender = src.get("from") or {}
    message = (cq.get("message") if cq else msg) or {}
    chat = message.get("chat") or {}
    if chat.get("type") != "private" or not isinstance(sender.get("id"), int):
        if cq:
            _tg("answerCallbackQuery", {"callback_query_id": cq.get("id"), "text": "Xabar eskirgan. Menyudan qayta oching"})
        return
    if msg and isinstance(msg.get("contact"), dict):
        return _contact(chat["id"], sender, msg["contact"])
    s = _session(sender["id"])
    if s is None:
        if cq:
            _tg("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "Ruxsat yo'q. /start bosing", "show_alert": True})
        else:
            send(chat["id"], "Chronix Super Admin boti.\n\nKirish uchun pastdagi «📱 Raqamni yuborish» tugmasini bosing. "
                             "Raqamingiz Super Admin raqami bilan solishtiriladi.", keyboard=CONTACT)
        return
    with api_session(s["user_id"]) as db:
        user = db.get(User, s["user_id"])
        if user is None or not user.is_superadmin:
            return
        db.info["user"] = user
        bot = Bot(db, sender["id"], s["phone"], chat["id"])
        try:
            if cq:
                bot.callback(cq, message)
            else:
                bot.message(str(msg.get("text") or "").strip(), s["state"])
        except (HTTPException, DBAPIError, Deny) as e:
            db.rollback()
            reason = _reason(e)
            if cq:
                _tg("answerCallbackQuery", {"callback_query_id": cq["id"], "text": reason[:190], "show_alert": True})
            else:
                send(chat["id"], f"⚠️ {esc(reason)}")


def _reason(e: Exception) -> str:
    if isinstance(e, Deny):
        return str(e)
    if isinstance(e, HTTPException):
        return e.detail.get("message", "Xato") if isinstance(e.detail, dict) else str(e.detail)
    from app.main import _DB_ERRORS                          # sayt bilan bir xil matn
    state = getattr(getattr(e, "orig", None), "sqlstate", None)
    if state in _DB_ERRORS:
        return _DB_ERRORS[state][2]
    log.error("Super Admin boti: baza xatosi %s", state)
    return "Server xatosi. Birozdan keyin qayta urining"


def money(n: int | float | None) -> str:
    return f"{int(n or 0):,}".replace(",", " ") + " so'm"


def days_left(until: datetime | None) -> str:
    if until is None:
        return "muddatsiz"
    sec = (until - datetime.now(timezone.utc)).total_seconds()
    return "muddati o'tgan" if sec <= 0 else f"{int(-(-sec // 86400))} kun qoldi"


def pager(prefix: str, page: int, total: int) -> list[list[dict]]:
    row = []
    if page > 0:
        row.append(btn("‹ Oldingi", f"{prefix}:{page - 1}"))
    if (page + 1) * PAGE < total:
        row.append(btn("Keyingi ›", f"{prefix}:{page + 1}"))
    return [row] if row else []


class Bot:
    def __init__(self, db: Session, tg_user: int, phone: str, chat: int):
        self.db, self.tg_user, self.phone, self.chat = db, tg_user, phone, chat
        self.uid: int = db.info["user"].id

    # ─── Kirish nuqtalari ────────────────────────────────────────────────────
    def message(self, body: str, state: dict | None) -> None:
        if state:
            _set_state(self.tg_user, None)                  # kutilgan matn bir martalik; menyu bosilsa ham bekor
        if body in SECTIONS:
            return send(self.chat, *self.view(SECTIONS[body]))
        if body.startswith("/chiqish"):
            _unlink(self.tg_user, self.uid)
            return send(self.chat, "Bu Telegram botdan uzildi. Qayta kirish uchun /start bosing.", keyboard=tg.REMOVE_KEYBOARD)
        if body.startswith("/") or not body:
            return send(self.chat, "🏠 <b>Chronix Super Admin</b>\n\nBo'limni tanlang.", keyboard=KEYBOARD)
        if state and state.get("do") == "find_business":
            return send(self.chat, *self.businesses(0, 0, body[:60]))
        if state and state.get("do") == "find_user":
            return send(self.chat, *self.users(0, body[:60]))
        if state and state.get("do") in ("sg", "lc"):
            self.reject(state["do"], int(state["id"]), body[:500])
            return send(self.chat, f"❌ <b>{esc(state.get('name'))}</b> rad etildi.\nSabab: {esc(body[:500])}")
        send(self.chat, "Bo'limni pastdagi tugmalardan tanlang.", keyboard=KEYBOARD)

    def callback(self, cq: dict, message: dict) -> None:
        data = str(cq.get("data") or "")
        head, _, rest = data.partition(":")
        toast = None
        mid = message.get("message_id")
        if head in ("sg", "lc") and rest[:1] in ("a", "r", "m", "t"):
            toast = self.review(head, rest, message)
        elif head == "ask":                                  # qidiruv matni
            _set_state(self.tg_user, {"do": rest})
            send(self.chat, "🔎 Muassasa nomi, direktor ismi yoki telefon raqamini yozing." if rest == "find_business"
                 else "🔎 Ism yoki telefon raqamini yozing.")
        elif head == "do":
            toast, view = self.act(rest)
            edit(self.chat, mid, *self.view(view))
        else:
            edit(self.chat, mid, *self.view(data))
        _tg("answerCallbackQuery", {"callback_query_id": cq["id"], **({"text": toast} if toast else {})})

    def view(self, data: str) -> tuple[str, list]:
        parts = data.split(":")
        n = [int(p) for p in parts[1:] if p.lstrip("-").isdigit()]
        match parts[0], parts[1] if len(parts) > 1 else "":
            case "sg", "l": return self.signups()
            case "sg", "o": return self.signup_card(n[0])
            case "lc", "l": return self.locations()
            case "lc", "o": return self.location_card(n[0])
            case "tr", _: return self.trials()
            case "bz", "l": return self.businesses(n[0], n[1])
            case "bz", "o": return self.business_card(n[0])
            case "bz", "c": return self.business_confirm(parts[2], n[0])
            case "rn", _: return self.renew_menu(n[0], n[1] if len(n) > 1 else None)
            case "ob", _: return self.subscriptions(n[0])
            case "us", "l": return self.users(n[0])
            case "us", "o": return self.user_card(n[0])
            case "us", "c": return self.user_confirm(n[0])
            case "st", _: return self.stats()
            case "an", _: return self.analytics()
            case "lg", _: return self.logins()
            case "au", _: return self.audit(n[0])
            case "pr", _: return self.prices()
            case "ty", _: return self.types()
            case "si", _: return self.site()
            case "ad", _: return self.admins()
        raise Deny("Tugma eskirgan. Menyudan qayta oching")

    def trace(self, what: str, entity: str, entity_id: int | None, business_id: int | None = None) -> None:
        """Amal asosiy Super Admin nomidan yoziladi; qaysi raqamdan bosilgani alohida qoladi."""
        audit.log(self.db, business_id, "bot", entity, entity_id, {"what": what, "phone": self.phone})
        self.db.commit()

    # ─── Arizalar va lokatsiyalar ────────────────────────────────────────────
    def _signups(self, status: str) -> list:
        return onboarding.list_signups(status=status, db=self.db)

    def signups(self) -> tuple[str, list]:
        rows = self._signups("pending")
        if not rows:
            return "📝 <b>Arizalar</b>\n\nKutilayotgan ariza yo'q.", []
        return (f"📝 <b>Arizalar</b> — {len(rows)} ta kutmoqda\n\nKo'rish uchun tanlang:",
                [[btn(f"{r.business_name} · {dt(r.created_at)[:5]}", f"sg:o:{r.business_id}")] for r in rows[:40]])

    def _point(self, business_id: int):
        return self.db.execute(text("""
            SELECT b.name, ST_Y(p.g::geometry) AS lat, ST_X(p.g::geometry) AS lng
              FROM businesses b
              LEFT JOIN business_location_requests q ON q.business_id = b.id AND q.status = 'pending'
              CROSS JOIN LATERAL (SELECT coalesce(q.location, b.location) AS g) p
             WHERE b.id = :b"""), {"b": business_id}).mappings().first()

    def signup_card(self, bid: int) -> tuple[str, list]:
        r = next((x for x in self._signups("pending") if x.business_id == bid), None)
        if r is None:
            raise Deny("Bu ariza allaqachon ko'rib chiqilgan")
        req = superadmin._read_business(self.db, bid).location_request
        src = req if req is not None and req.status == "pending" else r
        d = {"name": r.business_name, "type": r.category_name, "owner_name": r.owner_name, "owner_phone": r.owner_phone,
             "contact_phone": r.contact_phone, "team_size": r.team_size, "region": src.region, "city": src.city,
             "address": src.address, "at": r.created_at}
        p = self._point(bid)
        return tx.signup_text(d), [*tx.signup_buttons(bid, p["lat"] is not None), [btn("‹ Arizalar", "sg:l")]]

    def locations(self) -> tuple[str, list]:
        rows = superadmin.location_requests(db=self.db)
        if not rows:
            return "📍 <b>Lokatsiyalar</b>\n\nTasdiq kutayotgan joy yo'q.", []
        return (f"📍 <b>Lokatsiyalar</b> — {len(rows)} ta kutmoqda\n\nKo'rish uchun tanlang:",
                [[btn(self._name(b), f"lc:o:{b.location_request.id}")] for b in rows[:40]])

    def _location(self, rid: int):
        b = next((x for x in superadmin.location_requests(db=self.db) if x.location_request.id == rid), None)
        if b is None:
            raise Deny("Bu lokatsiya allaqachon ko'rib chiqilgan yoki direktor uni yangilagan")
        return b

    def location_card(self, rid: int) -> tuple[str, list]:
        b = self._location(rid)
        q = b.location_request
        d = {"name": self._name(b), "owner_name": b.owner_name, "owner_phone": b.owner_phone, "region": q.region, "city": q.city,
             "address": q.address, "moved_m": q.moved_m, "at": q.submitted_at}
        return tx.location_text(d), [*tx.location_buttons(rid, q.lat is not None), [btn("‹ Lokatsiyalar", "lc:l")]]

    def reject(self, kind: str, ref: int, reason: str | None) -> None:
        if kind == "sg":
            onboarding.reject_signup(SignupRejectIn(reason=reason), ref, self.db)
            self.trace("signup_reject", "business", ref)             # muassasa o'chgan — bog'lanmaydi
        else:
            bid = self._location(ref).id
            superadmin.reject_location(LocationRejectIn(reason=reason), ref, self.db)
            self.trace("location_reject", "location", bid, bid)

    def review(self, kind: str, rest: str, message: dict) -> str | None:
        """Tasdiqlash / rad etish / xarita. Xabar joyida yangilanadi, ma'lumoti ko'rinib turadi."""
        op, _, tail = rest.partition(":")
        ref_s, _, extra = tail.partition(":")
        ref = int(ref_s)
        mid, original = message.get("message_id"), esc(message.get("text") or "")
        if op == "m":
            if kind == "sg":
                p = self._point(ref)
                lat, lng = (p["lat"], p["lng"]) if p else (None, None)
            else:
                q = self._location(ref).location_request
                lat, lng = q.lat, q.lng
            if lat is None:
                raise Deny("Xaritada joy belgilanmagan yoki ariza ko'rib chiqilgan")
            _tg("sendLocation", {"chat_id": self.chat, "latitude": lat, "longitude": lng,
                                 "reply_parameters": {"message_id": mid, "allow_sending_without_reply": True}})
            return None
        if op == "a":
            if kind == "sg":
                onboarding.approve_signup(SignupApproveIn(), ref, self.db)
                self.trace("signup_approve", "business", ref, ref)
                note = f"\n{get_settings().trial_days} kunlik bepul sinov boshlandi."
            else:
                bid = self._location(ref).id
                superadmin.approve_location(ref, self.db)
                self.trace("location_approve", "location", bid, bid)
                note = "\nMijozlar ilovada shu joyni ko'radi."
            edit(self.chat, mid, f"{original}\n\n{tx.outcome('approved')}{note}")
            return "✅ Tasdiqlandi"
        reasons = REASONS if kind == "sg" else LOC_REASONS
        if op == "t":                                        # sababni o'zi yozadi
            name = self._signup_name(ref) if kind == "sg" else self._name(self._location(ref))
            _set_state(self.tg_user, {"do": kind, "id": ref, "name": name})
            send(self.chat, f"✏️ <b>{esc(name)}</b>: rad etish sababini yozing. Direktorga shu matn boradi.\n\n"
                            "Bekor qilish uchun menyudan istalgan bo'limni bosing.")
            return None
        if not extra:                                        # 1-qadam: sabab tanlash (tasdiqlash o'rnida)
            if kind == "sg":
                self._signup_name(ref)
            else:
                self._location(ref)
            _tg("editMessageReplyMarkup", {"chat_id": self.chat, "message_id": mid, "reply_markup": {"inline_keyboard": [
                *[[btn(f"❌ {label}", f"{kind}:r:{ref}:{k}")] for k, label in reasons.items()],
                [btn("❌ Sababsiz rad etish", f"{kind}:r:{ref}:0")], [btn("✏️ Sababni yozaman", f"{kind}:t:{ref}")],
                [btn("‹ Orqaga", f"{kind}:o:{ref}")]]}})
            return "Rad etilsa, ariza va muassasa o'chadi" if kind == "sg" else None
        reason = reasons.get(extra)
        self.reject(kind, ref, reason)
        edit(self.chat, mid, f"{original}\n\n{tx.outcome('rejected', reason)}")
        return "❌ Rad etildi"

    def _signup_name(self, bid: int) -> str:
        name = self.db.scalar(text("SELECT b.name FROM business_signups s JOIN businesses b ON b.id = s.business_id "
                                   "WHERE s.business_id = :b AND s.status = 'pending'"), {"b": bid})
        if name is None:
            raise Deny("Bu ariza allaqachon ko'rib chiqilgan")
        return name

    def trials(self) -> tuple[str, list]:
        rows = sorted(self._signups("trial"), key=lambda r: r.trial_ends_at)
        if not rows:
            return "⏳ <b>Sinovdagilar</b>\n\nHozir sinovda muassasa yo'q.", []
        out = [f"⏳ <b>Sinovdagilar</b> — {len(rows)} ta"]
        for r in rows[:25]:
            x = r.readiness
            missing = [] if x is None else [label for ok, label in (
                (x.logged_in, "kirmagan"), (x.services, "xizmat yo'q"), (x.staff, "mutaxassis yo'q"), (x.hours, "ish vaqti yo'q"),
                (x.location, "joy yo'q")) if not ok]
            out.append(f"\n<b>{esc(r.business_name)}</b> — {days_left(r.trial_ends_at)}\n{esc(r.owner_phone)} · "
                       + (f"⚠️ {', '.join(missing)}" if missing else "✅ tayyor"))
        return "\n".join(out), [[btn(r.business_name, f"bz:o:{r.business_id}")] for r in rows[:25]]

    # ─── Muassasalar ─────────────────────────────────────────────────────────
    @staticmethod
    def _name(b) -> str:
        return b.name + (f" · {b.branch_name}" if b.branch_name else "")

    def businesses(self, category: int, page: int, q: str | None = None) -> tuple[str, list]:
        rows = superadmin.list_businesses(db=self.db)
        if category:
            rows = [b for b in rows if b.category_id == category]
        if q:
            low, digits = q.lower(), "".join(c for c in q if c.isdigit())
            rows = [b for b in rows if low in self._name(b).lower() or low in (b.owner_name or "").lower()
                    or (len(digits) >= 3 and digits in (b.owner_phone or ""))]
            page = 0
        shown = rows[page * PAGE:(page + 1) * PAGE] if not q else rows[:30]
        mark = {"blocked": "🔴", "pending": "🟡"}
        kb = [[btn(f"{mark.get(b.status) or ('🟢' if b.operational else '⏸')} {self._name(b)}", f"bz:o:{b.id}")] for b in shown]
        if not q:
            kb += pager(f"bz:l:{category}", page, len(rows))
        title = f"🏢 <b>Muassasalar</b> — {len(rows)} ta" + (f"\nQidiruv: {esc(q)}" if q else "")
        if q and not rows:
            title += "\n\nTopilmadi."
        return (f"{title}\n\n🟢 ishlayapti  ⏸ to'xtagan  🟡 ariza  🔴 bloklangan", [*kb, [btn("🔎 Qidirish", "ask:find_business")]])

    def business_card(self, bid: int) -> tuple[str, list]:
        superadmin._business_or_404(self.db, bid)
        b = superadmin._read_business(self.db, bid)
        lines = [f"🏢 <b>{esc(self._name(b))}</b>", f"{esc(b.type_name)} · {STATUS.get(b.status, b.status)}"
                 + ("" if b.operational or b.status != "active" else ", ish to'xtagan"), "",
                 f"Direktor: {esc(b.owner_name)}", f"Telefon: {esc(b.owner_phone)}",
                 f"Oxirgi kirish: {dt(b.owner_last_login_at)}", f"Manzil: {esc(tx.place(b.model_dump()))}", "",
                 f"Tarif: {esc(b.plan_name or 'maxsus narx')}, {money(b.monthly_fee)}/oy",
                 f"Obuna: {dt(b.subscription_ends_at)[:10]} ({days_left(b.subscription_ends_at)})"
                 + ("" if b.is_active else ", qo'lda to'xtatilgan"),
                 f"Jami to'lagan: {money(b.paid_total)}", "",
                 f"Xodimlar: {b.staff_count} · Xizmatlar: {b.service_count} · Filiallar: {b.branch_count}",
                 f"Baho: {b.rating_avg:.1f} ({b.rating_count} ta)"]
        if b.parent_name:
            lines.insert(1, f"Filiali: {esc(b.parent_name)}")
        kb = []
        if b.status == "pending":
            if self.db.scalar(text("SELECT 1 FROM business_signups WHERE business_id = :b AND status = 'pending'"), {"b": bid}):
                kb.append([btn("📝 Arizani ko'rish", f"sg:o:{bid}")])
        elif b.status == "blocked":
            kb.append([btn("✅ Blokdan chiqarish", f"bz:c:unblock:{bid}")])
        else:
            kb.append([btn("💳 Obunani uzaytirish", f"rn:{bid}")])
            kb.append([btn("⏸ To'xtatish", f"bz:c:stop:{bid}") if b.is_active else btn("▶️ Yoqish", f"bz:c:start:{bid}"),
                       btn("🚫 Bloklash", f"bz:c:block:{bid}")])
        if b.location_request and b.location_request.status == "pending" and b.status != "pending":
            kb.append([btn("📍 Lokatsiyani ko'rish", f"lc:o:{b.location_request.id}")])
        return "\n".join(lines), [*kb, [btn("‹ Muassasalar", "bz:l:0:0")]]

    CONFIRM = {"block": ("bloklansinmi?", "Ilovadan yo'qoladi, direktor va xodimlar kira olmaydi.", "🚫 Ha, bloklash"),
               "unblock": ("blokdan chiqarilsinmi?", "Avvalgidek ishlaydi.", "✅ Ha, ochish"),
               "stop": ("ishi to'xtatilsinmi?", "Yangi bron olinmaydi, ma'lumotlar saqlanadi.", "⏸ Ha, to'xtatish"),
               "start": ("yoqilsinmi?", "Obuna muddati o'zgarmaydi.", "▶️ Ha, yoqish")}

    def business_confirm(self, op: str, bid: int) -> tuple[str, list]:
        if op not in self.CONFIRM:
            raise Deny("Tugma eskirgan")
        q, hint, yes = self.CONFIRM[op]
        name = self._name(superadmin._business_or_404(self.db, bid))
        return f"<b>{esc(name)}</b> {q}\n\n{hint}", [[btn(yes, f"do:bz:{op}:{bid}")], [btn("‹ Yo'q, orqaga", f"bz:o:{bid}")]]

    def act(self, rest: str) -> tuple[str, str]:
        """Tasdiqlangan amal. Qaytaradi: (qisqa javob, keyin ko'rsatiladigan sahifa)."""
        p = rest.split(":")
        if p[0] == "bz" and p[1] in self.CONFIRM:
            op, bid = p[1], int(p[2])
            if op in ("block", "unblock"):
                superadmin.set_business_status(BusinessStatusIn(status="blocked" if op == "block" else "active"), bid, self.db)
            else:
                superadmin.update_subscription(SubscriptionUpdate(is_active=op == "start"), bid, self.db)
            self.trace(f"business_{op}", "business", bid, bid)
            return "Bajarildi", f"bz:o:{bid}"
        if p[0] == "us":
            uid, status = int(p[2]), "blocked" if p[1] == "block" else "active"
            superadmin.set_user_status(StatusIn(status=status), uid, self.db)
            self.trace(f"user_{p[1]}", "user", uid)
            return "Bajarildi", f"us:o:{uid}"
        if p[0] == "rn":
            return self.renew(int(p[1]), int(p[2]), {"p": "payme", "c": "click"}[p[3]], int(p[4]), int(p[5]))
        if p[0] == "ad":
            target = next((a for a in _admins() if a["tg_user_id"] == int(p[1])), None)
            if target is None or not _unlink(target["tg_user_id"], self.uid):
                raise Deny("Allaqachon uzilgan")
            send(target["chat_id"], "Bu Telegram Super Admin botidan uzildi.", keyboard=tg.REMOVE_KEYBOARD)
            if target["tg_user_id"] == self.tg_user:
                return "Uzildi", "st"
            return "Uzildi", "ad"
        if p[0] == "lg":
            login_alerts.mark_read(db=self.db)
            return "O'qildi", "lg"
        raise Deny("Tugma eskirgan. Menyudan qayta oching")

    # ─── Obuna ───────────────────────────────────────────────────────────────
    def _head(self, bid: int):
        b = superadmin._business_or_404(self.db, bid)
        return b if b.parent_id is None else superadmin._business_or_404(self.db, b.parent_id)

    @staticmethod
    def _stamp(until: datetime | None) -> int:
        return int(until.timestamp()) if until else 0

    def renew_menu(self, bid: int, days: int | None) -> tuple[str, list]:
        head = self._head(bid)
        name = esc(head.name)
        if days is None:
            rows = [[btn(label, f"rn:{bid}:{d}") for d, label in pair] for pair in
                    (((30, "1 oy"), (90, "3 oy")), ((180, "6 oy"), (365, "12 oy")))]
            return (f"💳 <b>{name}</b>\nObuna: {dt(head.subscription_ends_at)[:10]} ({days_left(head.subscription_ends_at)})\n\n"
                    "Qancha muddatga uzaytiriladi?", [*rows, [btn("‹ Orqaga", f"bz:o:{bid}")]])
        if days not in (30, 90, 180, 365):
            raise Deny("Muddat noto'g'ri")
        q = superadmin.renew_quote(days=days, business_id=bid, db=self.db)
        lines = [f"💳 <b>{name}</b> — {q.months} oyga", "", f"Oylik: {money(q.monthly)}"]
        if q.discount_pct:
            lines.append(f"Paket chegirmasi: {q.discount_pct}%")
        if q.charges_amount:
            lines.append(f"Eski qarz: {money(q.charges_amount)}")
        if head.subscription_ends_at is None:
            lines.append("⚠️ Hozir obuna muddatsiz. Uzaytirilsa, muddat qo'yiladi va tugagach ish to'xtaydi.")
        lines += ["", f"<b>Jami: {money(q.amount)}</b>", "",
                  "Pul tushgan bo'lsa, qayerdan to'langanini bosing. Obuna darhol uzayadi va to'lov tarixga yoziladi."]
        key = f"do:rn:{bid}:{days}:%s:{q.amount}:{self._stamp(head.subscription_ends_at)}"
        return "\n".join(lines), [[btn("✅ Payme", key % "p"), btn("✅ Click", key % "c")], [btn("‹ Orqaga", f"rn:{bid}")]]

    def renew(self, bid: int, days: int, method: str, amount: int, stamp: int) -> tuple[str, str]:
        head_id = self._head(bid).id
        self.db.rollback()
        # Ikki marta bosish yoki ikki telefondan bir vaqtda: tugma yaratilgandagi muddat hali o'sha bo'lsagina uzayadi
        self.db.execute(text("SELECT pg_advisory_xact_lock(hashtext('superadmin_bot_renew'), :b)"), {"b": head_id})
        until = self.db.scalar(text("SELECT subscription_ends_at FROM businesses WHERE id = :b"), {"b": head_id})
        if self._stamp(until) != stamp:
            raise Deny("Obuna muddati shu orada o'zgargan. Muassasani qayta ochib tekshiring")
        self.db.expire_all()
        superadmin.renew_subscription(SubscriptionRenew(days=days, amount=amount, method=method, note="Telegram bot"), bid, self.db)
        self.trace("subscription_renew", "subscription", head_id, head_id)
        return "✅ Obuna uzaytirildi", f"bz:o:{bid}"

    def subscriptions(self, page: int) -> tuple[str, list]:
        rows = sorted((b for b in superadmin.list_businesses(db=self.db)
                       if b.parent_id is None and b.status == "active" and b.subscription_ends_at is not None),
                      key=lambda b: b.subscription_ends_at)
        now = datetime.now(timezone.utc)
        over = sum(b.subscription_ends_at <= now for b in rows)
        soon = sum(0 < (b.subscription_ends_at - now).total_seconds() <= 7 * 86400 for b in rows)
        return (f"💳 <b>Obunalar</b> — {len(rows)} ta\n\nMuddati o'tgan: {over}\n7 kun ichida tugaydi: {soon}\n\n"
                "Eng yaqin tugaydigani birinchi:",
                [*[[btn(f"{self._name(b)} · {days_left(b.subscription_ends_at)}", f"bz:o:{b.id}")]
                   for b in rows[page * PAGE:(page + 1) * PAGE]], *pager("ob:l", page, len(rows))])

    # ─── Direktorlar ─────────────────────────────────────────────────────────
    def users(self, page: int, q: str | None = None) -> tuple[str, list]:
        if q:
            res = superadmin.list_users(q=q, status=None, kind=None, limit=30, offset=0, db=self.db)
            body = f"👥 Qidiruv: {esc(q)} — {res.total} ta" + ("" if res.items else "\n\nTopilmadi.")
            return body, [*[[btn(f"{'🔴 ' if u.status == 'blocked' else ''}{u.full_name or u.phone}", f"us:o:{u.id}")] for u in res.items],
                          [btn("🔎 Qayta qidirish", "ask:find_user")]]
        owners: dict[int, list] = {}
        for b in superadmin.list_businesses(db=self.db):
            if b.owner_user_id is not None:
                owners.setdefault(b.owner_user_id, []).append(b)
        items = sorted(owners.items(), key=lambda kv: (kv[1][0].owner_name or "").lower())
        kb = [[btn(f"{'🔴 ' if bs[0].owner_status == 'blocked' else ''}{bs[0].owner_name or bs[0].owner_phone} · {bs[0].name}"
                   + (f" +{len(bs) - 1}" if len(bs) > 1 else ""), f"us:o:{uid}")]
              for uid, bs in items[page * PAGE:(page + 1) * PAGE]]
        return (f"👥 <b>Direktorlar</b> — {len(items)} ta", [*kb, *pager("us:l", page, len(items)),
                                                             [btn("🔎 Odam qidirish", "ask:find_user")]])

    def _user(self, uid: int) -> User:
        u = self.db.get(User, uid)
        if u is None:
            raise Deny("Foydalanuvchi topilmadi")
        return u

    def user_card(self, uid: int) -> tuple[str, list]:
        self.db.expire_all()
        u = self._user(uid)
        places = self.db.execute(text("""
            SELECT b.id, b.name, m.role::text AS role FROM business_members m JOIN businesses b ON b.id = m.business_id
             WHERE m.user_id = :u AND m.is_active ORDER BY b.name LIMIT 15"""), {"u": uid}).mappings().all()
        roles = {"owner": "direktor", "manager": "menejer", "receptionist": "qabulxona", "staff": "mutaxassis"}
        kb = [[btn(f"🏢 {p['name']}", f"bz:o:{p['id']}")] for p in places]
        if not u.is_superadmin:
            kb.append([btn("✅ Blokdan chiqarish" if u.status == "blocked" else "🚫 Bloklash", f"us:c:{uid}")])
        return "\n".join([
            f"👤 <b>{esc(u.full_name)}</b>", f"Telefon: {esc(u.phone)}", f"Holati: {STATUS.get(u.status, esc(u.status))}",
            f"Oxirgi kirish: {dt(u.last_login_at)}",
            "Muassasalar: " + (", ".join(f"{esc(p['name'])} ({roles.get(p['role'], p['role'])})" for p in places) or "yo'q, mijoz"),
        ]), [*kb, [btn("‹ Direktorlar", "us:l:0")]]

    def user_confirm(self, uid: int) -> tuple[str, list]:
        u = self._user(uid)
        blocked = u.status == "blocked"
        body = ("blokdan chiqarilsinmi?" if blocked else "bloklansinmi?\n\nHamma qurilmadan chiqadi va qayta kira olmaydi.")
        return f"<b>{esc(u.full_name or u.phone)}</b> {body}", [
            [btn("✅ Ha, ochish" if blocked else "🚫 Ha, bloklash", f"do:us:{'unblock' if blocked else 'block'}:{uid}")],
            [btn("‹ Yo'q, orqaga", f"us:o:{uid}")]]

    # ─── Ko'rish bo'limlari ──────────────────────────────────────────────────
    def stats(self) -> tuple[str, list]:
        s = superadmin.platform_stats(db=self.db)
        lines = ["📊 <b>Statistika</b>", "", "<b>Muassasalar</b>", f"Jami: {s.businesses_total}",
                 f"Ishlayapti: {s.businesses_operational}", f"To'xtagan: {s.businesses_suspended}", f"Ariza: {s.businesses_pending}",
                 f"Bloklangan: {s.businesses_blocked}", f"Ilovada ko'rinadi: {s.businesses_listed}", "",
                 "<b>Odamlar</b>", f"Mijozlar: {s.clients_total}", f"Xodimlar: {s.staff_total}", "",
                 "<b>Bronlar</b>", f"Bugun: {s.bookings_today}", f"30 kun: {s.bookings_30d} (oldingi 30 kun: {s.bookings_30d_prev})", "",
                 "<b>Obuna tushumi</b>", f"Shu oy: {money(s.revenue_this_month)}", f"O'tgan oy: {money(s.revenue_prev_month)}", "",
                 f"Baholar: {s.reviews_total} ta, o'rtacha {s.rating_avg or '—'}"]
        if s.expiring_soon:
            lines += ["", "<b>7 kun ichida obunasi tugaydi</b>",
                      *[f"• {esc(e.name)} — {days_left(e.subscription_ends_at)}" for e in s.expiring_soon[:10]]]
        return "\n".join(lines), [[btn("🔄 Yangilash", "st")]]

    def analytics(self) -> tuple[str, list]:
        o = analytics.overview(days=30, db=self.db)
        q = analytics.searches(days=30, db=self.db)
        lines = ["📈 <b>Analitika</b>, 30 kun", "", f"Bugun faol: {o.dau}", f"7 kunda faol: {o.wau}", f"30 kunda faol: {o.mau}", "",
                 f"Yangi foydalanuvchilar: {o.users_new}", f"Ilova o'rnatilgan qurilmalar: {o.devices_total} (yangi: {o.devices_new})",
                 f"Faol muassasalar: {o.businesses_active}", "", f"Qidiruvlar: {q.total}"]
        if q.top:
            lines += ["", "<b>Ko'p qidirilgan</b>", *[f"• {esc(r.query)} — {r.count}" for r in q.top[:8]]]
        if q.zero:
            lines += ["", "<b>Qidirilgan, lekin topilmagan</b>", *[f"• {esc(r.query)} — {r.zero_results}" for r in q.zero[:8]]]
        return "\n".join(lines), [[btn("🔄 Yangilash", "an")]]

    def logins(self) -> tuple[str, list]:
        d = login_alerts.login_alerts(db=self.db)
        unread = sum(i.unread for i in d.items)
        lines = [f"🔐 <b>Panelga kirishlar</b>{f' — {unread} ta yangi' if unread else ''}"]
        for i in d.items[:10]:
            lines.append(f"\n{'🆕 ' if i.unread else ''}{dt(i.created_at)}\n{esc(i.device)} · IP {esc(i.ip)}")
        if not d.items:
            lines.append("\nHali kirish yozilmagan.")
        if d.attempts:
            why = {"wrong_password": "parol noto'g'ri", "wrong_code": "kod noto'g'ri", "locked": "vaqtincha bloklandi"}
            lines += ["\n<b>Muvaffaqiyatsiz urinishlar</b>",
                      *[f"• {dt(a.created_at)} — {why.get(a.reason, esc(a.reason))}, IP {esc(a.ip)}" for a in d.attempts[:5]]]
        return "\n".join(lines), [[btn("✅ Hammasini o'qildi qilish", "do:lg:read")]] if unread else []

    def audit(self, before: int) -> tuple[str, list]:
        rows = superadmin.audit_log(business_id=None, entity_type=None, user_id=None, platform_only=False,
                                    before_id=before or None, limit=15, db=self.db)
        if not rows:
            return "📜 <b>Audit jurnali</b>\n\nYozuv yo'q.", []
        out = ["📜 <b>Audit jurnali</b>"]
        for a in rows:
            out.append(f"\n{dt(a.created_at)} · {esc(a.user_name or a.user_phone or 'tizim')}\n"
                       f"{esc(ENTITIES.get(a.entity_type, a.entity_type))}: {esc(ACTIONS.get(a.action, a.action))}"
                       + (f" ({esc(a.business_name)})" if a.business_name else ""))
        kb = [btn("Eskiroqlari ›", f"au:{rows[-1].id}")] if len(rows) == 15 else []
        if before:
            kb.insert(0, btn("« Boshiga", "au:0"))
        return "\n".join(out), [kb] if kb else []

    def prices(self) -> tuple[str, list]:
        out = ["💰 <b>Narxlar</b>", "", "<b>Tariflar</b>"]
        out += [f"• {esc(p.name)} — {money(p.monthly_fee)}/oy, filialga {p.branch_discount_pct}% chegirma{'' if p.is_active else ' (o‘chiq)'}"
                for p in superadmin.billing_plans(db=self.db)]
        out += ["", "<b>Paket chegirmalari</b>", *[f"• {p.months} oy — {p.discount_pct}%{'' if p.is_active else ' (o‘chiq)'}"
                                                   for p in superadmin.billing_packages(db=self.db)]]
        mods = [m for m in superadmin.module_prices(db=self.db) if m.is_addon]
        if mods:
            out += ["", "<b>Qo'shimcha modullar</b>", *[f"• {esc(m.name)} — {money(m.monthly_fee)}/oy" for m in mods]]
        s = superadmin.billing_settings(db=self.db)
        out += ["", f"To'lovsiz muhlat: {s.activation_grace_days} kun, yangi filialga {s.branch_grace_days} kun"]
        return self._on_site("\n".join(out), "narxlar")

    def types(self) -> tuple[str, list]:
        rows = superadmin.list_types(db=self.db)
        return ("🗂 <b>Muassasa turlari</b>\n\nTurni bossangiz, shu turdagi muassasalar chiqadi.",
                [*[[btn(f"{'' if r.is_active else '⏸ '}{r.name_uz} — {r.business_count}", f"bz:l:{r.id}:0")] for r in rows],
                 *self._link("turlar")])

    def site(self) -> tuple[str, list]:
        s = site.get_settings_admin(db=self.db)
        pairs = (("Telefon", s.phone), ("Email", s.email), ("Manzil", s.address_uz), ("Ish vaqti", s.work_hours_uz),
                 ("Telegram", s.telegram_url), ("Instagram", s.instagram_url), ("YouTube", s.youtube_url),
                 ("Google Play", s.play_url), ("App Store", s.appstore_url))
        return self._on_site("🌐 <b>Sayt sozlamalari</b>\n\n" + "\n".join(f"{k}: {esc(v)}" for k, v in pairs), "sayt")

    @staticmethod
    def _link(path: str) -> list:
        url = (get_settings().admin_panel_url or "").rstrip("/")
        return [[{"text": "✏️ Saytda o'zgartirish", "url": f"{url}/superadmin/{path}"}]] if url.startswith("https://") else []

    def _on_site(self, body: str, path: str) -> tuple[str, list]:
        return body + "\n\nO'zgartirish faqat saytda.", self._link(path)

    def admins(self) -> tuple[str, list]:
        rows = _admins()
        out = ["🤖 <b>Bot adminlari</b>", ""]
        out += [f"• {esc(a['phone'])} — {esc(a['name'])}, {dt(a['linked_at'])} dan" + (" (siz)" if a["tg_user_id"] == self.tg_user else "")
                for a in rows]
        return "\n".join([*out, "", "Uzilgan Telegram botni ishlata olmaydi, qayta kirish uchun raqamini yana tasdiqlaydi."]), [
            [btn(f"Uzish: {a['phone']}", f"do:ad:{a['tg_user_id']}")] for a in rows if a["tg_user_id"] != self.tg_user]
