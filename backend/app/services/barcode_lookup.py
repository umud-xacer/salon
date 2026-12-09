"""Shtrix-kod bo'yicha mahsulot nomini ochiq tashqi bazalardan izlash.

Manbalar (kalitsiz, bepul):
  - Open Food Facts / Open Beauty Facts / Open Products Facts — ochiq (ODbL) bazalar: oziq-ovqat, kosmetika
    (shampun, krem, bo'yoq — salonlar uchun eng foydalisi), maishiy buyumlar;
  - UPCitemdb (trial) — umumiy tovarlar, kuniga ~100 so'rov (bitta IP).
Hammasi parallel, umumiy vaqt chegarasi bilan: xizmat javob bermasa ham oyna qotmaydi — None qaytadi.
Faqat kod yuboriladi (shaxsiy ma'lumot yo'q). Natija bazada keshlanadi (sql/077), qayta so'ralmaydi.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait

import httpx

from app.core.config import get_settings

log = logging.getLogger("barcode")
_UA = "Chronix/1.0 (inventory barcode lookup; https://chronix.uz)"
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="barcode")
_FACTS = {
    "openbeautyfacts": "https://world.openbeautyfacts.org",
    "openfoodfacts": "https://world.openfoodfacts.org",
    "openproductsfacts": "https://world.openproductsfacts.org",
}
_PRIORITY = ["openbeautyfacts", "openfoodfacts", "openproductsfacts", "upcitemdb"]


def is_gtin(code: str) -> bool:
    """EAN-8/UPC-A/EAN-13/GTIN-14 va nazorat raqami to'g'ri. Ichki (do'kon) kodlar tashqariga yuborilmaydi."""
    if not code.isdigit() or len(code) not in (8, 12, 13, 14):
        return False
    digits = [int(c) for c in code]
    body, check = digits[:-1], digits[-1]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return (10 - total % 10) % 10 == check


def _clean(*parts: str | None, limit: int = 120) -> str | None:
    text = " ".join(" ".join(p.split()) for p in parts if p and p.strip())
    return text[:limit].strip() or None


def _facts(source: str, code: str, client: httpx.Client) -> tuple[str, str | None] | None:
    r = client.get(f"{_FACTS[source]}/api/v2/product/{code}.json",
                   params={"fields": "product_name,product_name_ru,product_name_en,brands,quantity,categories"})
    if r.status_code != 200:
        return None
    d = r.json()
    p = d.get("product") or {}
    if d.get("status") != 1 or not p:
        return None
    title = p.get("product_name") or p.get("product_name_ru") or p.get("product_name_en")
    if not title:
        return None
    brand = (p.get("brands") or "").split(",")[0].strip()
    quantity = re.sub(r"\s*(℮|\be)$", "", (p.get("quantity") or "").strip())     # "400 g ℮" — Yevropa belgisi
    name = _clean(brand if brand and brand.lower() not in title.lower() else None, title, quantity)
    category = _clean((p.get("categories") or "").split(",")[-1], limit=80)
    return (name, category) if name and len(name) >= 2 else None


def _upcitemdb(code: str, client: httpx.Client) -> tuple[str, str | None] | None:
    r = client.get("https://api.upcitemdb.com/prod/trial/lookup", params={"upc": code})
    if r.status_code != 200:
        return None
    items = r.json().get("items") or []
    if not items:
        return None
    name = _clean(items[0].get("title"))
    category = _clean((items[0].get("category") or "").split(">")[-1], limit=80)
    return (name, category) if name and len(name) >= 2 else None


class Lookup:
    """result — (nom, kategoriya, manba) yoki None; definitive — hamma manba javob berdi (topilmadi deb keshlash mumkin).
    Tarmoq xatosi/timeout bo'lsa definitive=False: "topilmadi" keshlanmaydi, keyingi skanerda qayta uriniladi."""
    def __init__(self, result: tuple[str, str | None, str] | None, definitive: bool):
        self.result, self.definitive = result, definitive


_FAILED = object()


def lookup_external(code: str) -> Lookup:
    """Hech qachon xato tashlamaydi va timeout'dan ko'p kutmaydi."""
    s = get_settings()
    if not s.barcode_lookup_external or not is_gtin(code):
        return Lookup(None, False)
    timeout = s.barcode_lookup_timeout
    with httpx.Client(timeout=timeout, headers={"User-Agent": _UA}, follow_redirects=True) as client:
        def run(source: str):
            try:
                return _upcitemdb(code, client) if source == "upcitemdb" else _facts(source, code, client)
            except Exception as e:                      # tarmoq, JSON, limit — keyingi manba
                log.info("barcode %s: %s", source, type(e).__name__)
                return _FAILED
        futures = {src: _POOL.submit(run, src) for src in _PRIORITY}
        wait(futures.values(), timeout=timeout + 0.5)
        results = {src: (f.result() if f.done() else _FAILED) for src, f in futures.items()}
    for src in _PRIORITY:                               # ustuvorlik tartibida birinchi topilgani
        res = results[src]
        if res and res is not _FAILED:
            return Lookup((res[0], res[1], src), True)
    return Lookup(None, all(r is not _FAILED for r in results.values()))
