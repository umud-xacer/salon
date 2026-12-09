"""Skanerda nomni aniqlash: o'z ombori -> o'rganilgan nom -> jamoa (2+ muassasa) -> tashqi manba (kesh bilan)."""
import pytest

from app.api.v1 import inventory as inv
from app.services.barcode_lookup import Lookup, is_gtin
from tests.conftest import add_member, auth_header, create_business

API = "/api/v1"
GTIN = "4006381333931"          # nazorat raqami to'g'ri


@pytest.fixture
def external(monkeypatch):
    calls = []
    answer = {"value": Lookup(None, True)}

    def fake(code):
        calls.append(code)
        return answer["value"]
    monkeypatch.setattr(inv, "lookup_external", fake)
    return calls, answer


def _biz(client, superadmin):
    return create_business(client, superadmin, modules=("booking", "inventory"))


def _look(client, biz, code, actor=None):
    return client.get(f"{API}/businesses/{biz['id']}/products/barcode-lookup/{code}",
                      headers=auth_header(actor or biz["owner"]))


def _create(client, biz, **body):
    r = client.post(f"{API}/businesses/{biz['id']}/products", headers=auth_header(biz["owner"]), json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_gtin_checksum():
    assert is_gtin(GTIN) and is_gtin("96385074") and is_gtin("036000291452")
    assert not is_gtin("4006381333932") and not is_gtin("ABC-123") and not is_gtin("12345")


def test_own_product_first_then_learned(client, superadmin, external):
    calls, _ = external
    biz = _biz(client, superadmin)
    p = _create(client, biz, name="Lidokain 10% sprey", unit="флакон", barcode="4780000000014")
    d = _look(client, biz, "4780000000014").json()
    assert d["product"]["id"] == p["id"] and d["suggestion"] is None and calls == []

    # Ommaviy qo'shishda ham o'rganiladi; mahsulot nomi o'zgartirilsa — yangi nom eslab qolinadi
    r = client.put(f"{API}/businesses/{biz['id']}/products/{p['id']}", headers=auth_header(biz["owner"]),
                   json={"name": "Lidokain sprey 38 g", "unit": "flakon", "barcode": None})
    assert r.status_code == 200
    # Kod mahsulotdan olib tashlandi — endi "o'zimiz bergan nom" taklif qilinadi, tashqi so'rov yo'q
    d = _look(client, biz, "4780000000014").json()
    assert d["product"] is None and d["suggestion"]["name"] == "Lidokain 10% sprey"
    assert d["suggestion"]["source"] == "own" and d["suggestion"]["unit"] == "flakon" and calls == []


def test_community_needs_two_businesses(client, superadmin, external):
    calls, _ = external
    a, b, c = _biz(client, superadmin), _biz(client, superadmin), _biz(client, superadmin)
    code = "4780000000021"
    _create(client, a, name="Shpris 5 ml", barcode=code)
    # Bitta muassasa kiritgani boshqasiga ko'rinmaydi (shaxsiy nom sizmaydi)
    assert _look(client, c, code).json() == {"product": None, "suggestion": None}
    _create(client, b, name="  shpris 5 ML ", barcode=code)
    d = _look(client, c, code).json()
    assert d["suggestion"]["source"] == "community" and d["suggestion"]["name"].lower().startswith("shpris")


def test_external_used_and_cached(client, superadmin, external):
    calls, answer = external
    a, b = _biz(client, superadmin), _biz(client, superadmin)
    answer["value"] = Lookup(("Ferrero Nutella 400 g", "Spreads", "openfoodfacts"), True)
    d = _look(client, a, GTIN).json()
    assert d["suggestion"] == {"name": "Ferrero Nutella 400 g", "unit": None, "category": "Spreads", "source": "openfoodfacts"}
    # Keshdan: boshqa muassasa ham, tashqi so'rovsiz
    assert _look(client, b, GTIN).json()["suggestion"]["name"] == "Ferrero Nutella 400 g"
    assert calls == [GTIN]


def test_external_miss_cached_but_failure_not(client, superadmin, external):
    calls, answer = external
    biz = _biz(client, superadmin)
    answer["value"] = Lookup(None, False)                 # tarmoq xatosi — keshlanmaydi
    assert _look(client, biz, "96385074").json() == {"product": None, "suggestion": None}
    answer["value"] = Lookup(None, True)                  # hamma manba "yo'q" dedi — 7 kun keshlanadi
    assert _look(client, biz, "96385074").json()["suggestion"] is None
    assert _look(client, biz, "96385074").json()["suggestion"] is None
    assert calls == ["96385074", "96385074"]


def test_lookup_requires_manage(client, superadmin, external):
    biz, other = _biz(client, superadmin), _biz(client, superadmin)
    staff = add_member(client, biz, "staff")
    assert _look(client, biz, GTIN, actor=staff["tokens"]).status_code == 403
    assert _look(client, biz, GTIN, actor=other["owner"]).status_code == 403
    assert _look(client, biz, "bad code!").status_code in (404, 422)
