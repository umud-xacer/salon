"""Super Admin boti xabarlarining umumiy matnlari: bot (API) va worker bir xil ko'rinishda yuboradi. HTML."""
from datetime import datetime
from html import escape
from zoneinfo import ZoneInfo

from app.core.config import get_settings

TZ = ZoneInfo("Asia/Tashkent")
TEAM = {"1": "Faqat o'zi", "2-5": "2–5 kishi", "6-10": "6–10 kishi", "11-20": "11–20 kishi", "21+": "21 va ko'p kishi"}


def esc(v: object) -> str:
    return escape(str(v), quote=False) if v not in (None, "") else "—"


def btn(label: str, data: str) -> dict:
    return {"text": label, "callback_data": data}


def dt(v: datetime | str | None) -> str:
    if not v:
        return "—"
    at = datetime.fromisoformat(v) if isinstance(v, str) else v
    return f"{at.astimezone(TZ):%d.%m.%Y %H:%M}"


def place(d: dict) -> str:
    return ", ".join(str(d[k]) for k in ("region", "city", "address") if d.get(k))


def signup_text(d: dict) -> str:
    return "\n".join([
        f"📝 <b>{esc(d['name'])}</b>", "Yangi ariza", "",
        f"Yo'nalish: {esc(d['type'])}",
        f"Direktor: {esc(d['owner_name'])}", f"Telefon: {esc(d['owner_phone'])}",
        f"Aloqa uchun: {esc(d['contact_phone'])}",
        f"Jamoa: {esc(TEAM.get(d['team_size'], d['team_size']))}",
        f"Manzil: {esc(place(d))}", f"Yuborilgan: {dt(d['at'])}"])


def location_text(d: dict) -> str:
    lines = [f"📍 <b>{esc(d['name'])}</b>", "Lokatsiya tasdiq kutyapti", "",
             f"Direktor: {esc(d['owner_name'])}, {esc(d['owner_phone'])}", f"Yangi manzil: {esc(place(d))}"]
    if d.get("moved_m") is not None:
        lines.append(f"Hozirgi joydan: {d['moved_m']:,} m uzoqda".replace(",", " "))
    return "\n".join([*lines, f"Yuborilgan: {dt(d['at'])}"])


def signup_buttons(bid: int, has_point: bool) -> list[list[dict]]:
    rows = [[btn(f"✅ Tasdiqlash ({get_settings().trial_days} kun)", f"sg:a:{bid}"), btn("❌ Rad etish", f"sg:r:{bid}")]]
    return [*rows, [btn("🗺 Xaritada ko'rish", f"sg:m:{bid}")]] if has_point else rows


def location_buttons(rid: int, has_point: bool) -> list[list[dict]]:
    rows = [[btn("✅ Tasdiqlash", f"lc:a:{rid}"), btn("❌ Rad etish", f"lc:r:{rid}")]]
    return [*rows, [btn("🗺 Xaritada ko'rish", f"lc:m:{rid}")]] if has_point else rows


def notice(kind: str, ref_id: int, d: dict) -> tuple[str, list[list[dict]]]:
    if kind == "signup":
        return "🔔 " + signup_text(d), signup_buttons(ref_id, d["has_point"])
    return "🔔 " + location_text(d), location_buttons(ref_id, d["has_point"])


def outcome(kind: str | None, reason: str | None = None) -> str:
    if kind == "approved":
        return "✅ <b>Tasdiqlandi</b>"
    if kind == "rejected":
        return "❌ <b>Rad etildi</b>" + (f"\nSabab: {esc(reason)}" if reason else "")
    return "ℹ️ Endi tasdiq kutmayapti (ma'lumot o'zgargan)"
