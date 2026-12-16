"""Yordam boti murojaatlari (sql/104_support.sql, app/api/v1/support.py)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import worker
from app.api.v1.support import mask_pii
from app.db.session import api_session
from tests.conftest import auth_header, new_phone, otp_login
from tests.test_superadmin_bot import MAIN, owner_db, tgm  # noqa: F401
from tests.test_social_auth import bot  # noqa: F401

API = "/api/v1"
CHAT = 770_001


def ticket(**over):
    return {"platform": "android", "category": "map", "screen": "Qidiruv / xarita", "app_version": "1.0.3",
            "device": "Samsung A54, Android 14", "message": "Xaritada qayerda turganim ko'rinmayapti"} | over


def _uid(tokens) -> int:
    import jwt
    return int(jwt.decode(tokens["access_token"], options={"verify_signature": False})["sub"])


@pytest.fixture()
def clean(owner_db):  # noqa: F811
    with owner_db.begin() as c:
        c.execute(text("DELETE FROM support_tickets"))
    yield
    with owner_db.begin() as c:
        c.execute(text("DELETE FROM support_tickets"))


def test_mask_pii():
    s = mask_pii("Kartam 8600 1234 5678 9012, parolim: Salom2026 tel +998 90 123 45 67 xato chiqdi")
    assert "8600" not in s and "Salom2026" not in s and "45 67" not in s
    assert "xato chiqdi" in s and "[karta yashirildi]" in s


def test_user_ticket_flow_fixed_and_invalid(client, superadmin, clean, owner_db):  # noqa: F811
    me = otp_login(client, new_phone())
    other = otp_login(client, new_phone())
    r = client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket())
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    assert r.json()["key"] is None
    client.post(f"{API}/support/tickets", headers=auth_header(other), json=ticket(message="Push kelmayapti telefonga"))

    # Foydalanuvchi faqat o'zinikini ko'radi
    mine = client.get(f"{API}/support/tickets", headers=auth_header(me)).json()
    assert [t["id"] for t in mine] == [tid] and mine[0]["status"] == "new"
    # Oddiy foydalanuvchi Super Admin bo'limiga kira olmaydi
    assert client.get(f"{API}/superadmin/support/tickets", headers=auth_header(me)).status_code == 403
    assert client.patch(f"{API}/superadmin/support/tickets/{tid}", headers=auth_header(me),
                        json={"status": "fixed"}).status_code == 403

    # Super Admin hammasini ko'radi + guruhlangan analitika
    sa = auth_header(superadmin)
    rows = client.get(f"{API}/superadmin/support/tickets", headers=sa).json()
    assert {t["id"] for t in rows} >= {tid} and len(rows) == 2
    summ = client.get(f"{API}/superadmin/support/summary", headers=sa).json()
    assert summ["total"] == 2 and summ["open"] == 2
    g = summ["groups"][0]
    assert g["category"] == "map" and g["platform"] == "android" and g["people"] == 2 and g["tickets"] == 2

    # Tuzatildi -> foydalanuvchiga uzr bilan xabar (bildirishnoma); qayta bosilsa takrorlanmaydi
    assert client.patch(f"{API}/superadmin/support/tickets/{tid}", headers=sa,
                        json={"status": "fixed", "note": "Yangi versiyada tuzatildi"}).status_code == 204
    client.patch(f"{API}/superadmin/support/tickets/{tid}", headers=sa, json={"status": "fixed"})
    with owner_db.connect() as c:
        n = c.execute(text("SELECT title, body FROM notifications WHERE user_id = :u AND type = 'support_reply'"),
                      {"u": _uid(me)}).all()
    assert len(n) == 1 and n[0].title == "Muammo bartaraf etildi" and "uzr" in n[0].body and "Yangi versiyada" in n[0].body
    t = client.get(f"{API}/support/tickets", headers=auth_header(me)).json()[0]
    assert t["status"] == "fixed" and t["resolved_at"] and t["admin_note"] == "Yangi versiyada tuzatildi"

    # O'rinsiz -> "qaytadan tekshirib ko'ring"
    oid = rows[0]["id"] if rows[0]["id"] != tid else rows[1]["id"]
    client.patch(f"{API}/superadmin/support/tickets/{oid}", headers=sa, json={"status": "invalid"})
    with owner_db.connect() as c:
        body = c.scalar(text("SELECT body FROM notifications WHERE user_id = :u AND type = 'support_reply'"),
                        {"u": _uid(other)})
    assert "qaytadan tekshirib ko'ring" in body
    assert client.patch(f"{API}/superadmin/support/tickets/999999999", headers=sa,
                        json={"status": "fixed"}).status_code == 404


def test_guest_ticket_with_key_and_rate_limit(client, superadmin, clean):
    r = client.post(f"{API}/support/guest-tickets", json=ticket(platform="web", contact="+998 90 111 22 33",
                                                                message="Ro'yxatdan o'tishda xato chiqdi"))
    assert r.status_code == 201, r.text
    key = r.json()["key"]
    assert key and len(key) >= 40
    got = client.get(f"{API}/support/guest-tickets", headers={"X-Support-Keys": key}).json()
    assert len(got) == 1 and got[0]["status"] == "new"
    assert client.get(f"{API}/support/guest-tickets", headers={"X-Support-Keys": "x" * 43}).json() == []
    # Javob mehmonga kalit orqali ko'rinadi
    client.patch(f"{API}/superadmin/support/tickets/{got[0]['id']}", headers=auth_header(superadmin),
                 json={"status": "invalid", "note": "Telefon raqamni +998 bilan kiriting"})
    got = client.get(f"{API}/support/guest-tickets", headers={"X-Support-Keys": key}).json()
    assert got[0]["status"] == "invalid" and "+998" in got[0]["admin_note"]
    # Mehmon IP'si soatiga 3 ta
    assert client.post(f"{API}/support/guest-tickets", json=ticket(platform="web")).status_code == 422   # raqamsiz
    assert client.post(f"{API}/support/guest-tickets", json=ticket(platform="web", contact="12")).status_code == 422
    codes = [client.post(f"{API}/support/guest-tickets", json=ticket(platform="web", contact="901112233")).status_code
             for _ in range(3)]
    assert codes == [201, 201, 429]


def test_user_rate_limit_and_validation(client, clean):
    me = otp_login(client, new_phone())
    codes = [client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket()).status_code for _ in range(6)]
    assert codes == [201] * 5 + [429]
    other = otp_login(client, new_phone())
    for bad in (ticket(category="hack"), ticket(message="ab"), ticket(platform="pc"), ticket(message="x" * 2001)):
        assert client.post(f"{API}/support/tickets", headers=auth_header(other), json=bad).status_code == 422
    assert client.post(f"{API}/support/tickets", json=ticket()).status_code == 401


def test_support_rls(client, clean):
    me = otp_login(client, new_phone())
    client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket())
    stranger = otp_login(client, new_phone())
    with api_session(_uid(stranger)) as db:
        assert db.scalar(text("SELECT count(*) FROM support_tickets")) == 0
        for sql in ("INSERT INTO support_tickets (user_id, platform, category, message) VALUES (app.uid(), 'web', 'map', 'salom dunyo')",
                    "UPDATE support_tickets SET status = 'fixed'",
                    "SELECT app.support_set_status(1, 'fixed', NULL)",
                    "SELECT * FROM app.support_tg_due()"):
            with pytest.raises(DBAPIError) as e:
                db.execute(text(sql))
            assert e.value.orig.sqlstate == "42501"
            db.rollback()
    with api_session(None) as db:                                  # mehmon kalitsiz yarata olmaydi
        with pytest.raises(DBAPIError):
            db.execute(text("SELECT app.support_create('web', 'map', NULL, NULL, NULL, 'salom dunyo', NULL, NULL, NULL)"))


def test_new_ticket_goes_to_superadmin_telegram(client, clean, tgm, owner_db):  # noqa: F811
    with owner_db.begin() as c:
        c.execute(text("INSERT INTO superadmin_bot_admins (tg_user_id, chat_id, phone) VALUES (:t, :c, :p)"),
                  {"t": 990_001, "c": CHAT, "p": MAIN})
    me = otp_login(client, new_phone())
    client.post(f"{API}/support/tickets", headers=auth_header(me),
                json=ticket(message="Bron qilsam <b>xato</b> chiqyapti"))
    assert worker.send_support_telegram() == 1
    texts = tgm.texts(CHAT)
    assert len(texts) == 1
    assert "Yangi murojaat" in texts[0] and "Mana shunday muammo" in texts[0] and "&lt;b&gt;xato" in texts[0]
    assert "Android ilova" in texts[0] and "Qidiruv / xarita" in texts[0] and "Samsung" in texts[0]
    assert worker.send_support_telegram() == 0                     # ikkinchi marta ketmaydi
    # Tarmoq uzilsa belgilanmaydi — keyin qayta uriniladi
    client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket(message="Ikkinchi muammo bor"))
    tgm.fail = RuntimeError("tarmoq yo'q")
    assert worker.send_support_telegram() == 0
    tgm.fail = None
    assert worker.send_support_telegram() == 1


def test_account_detected_and_contact(client, superadmin, clean, tgm, owner_db):  # noqa: F811
    """Kirgan foydalanuvchi: akkaunt avtomatik; matnda boshqa raqam — o'sha akkaunt aniqlanadi; bog'lanish raqami saqlanadi."""
    with owner_db.begin() as c:
        c.execute(text("INSERT INTO superadmin_bot_admins (tg_user_id, chat_id, phone) VALUES (:t, :c, :p)"),
                  {"t": 990_002, "c": CHAT, "p": MAIN})
    other_phone = new_phone()
    otp_login(client, other_phone)                                  # matnda tilga olinadigan boshqa akkaunt
    me_phone = new_phone()
    me = otp_login(client, me_phone)
    r = client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket(
        message=f"Onamning akkaunti {other_phone} ga kira olmayapmiz, mening raqamim {me_phone}", contact="+998 90 777 66 55"))
    assert r.status_code == 201, r.text
    row = next(x for x in client.get(f"{API}/superadmin/support/tickets", headers=auth_header(superadmin)).json()
               if x["id"] == r.json()["id"])
    assert row["who"].startswith(f"Akkaunt #{_uid(me)}") and me_phone in row["who"]
    assert row["about_phone"] == other_phone and row["about_who"].startswith("Akkaunt #")
    assert row["contact"] == "+998907776655"
    assert other_phone not in row["message"]                        # matnda raqam baribir yashirilgan
    assert worker.send_support_telegram() == 1
    msg = tgm.texts(CHAT)[-1]
    assert "Bog'lanish: +998907776655" in msg and f"shu akkaunt haqida: {other_phone}" in msg
    # O'z raqamini yozsa — "boshqa akkaunt" deb olinmaydi; noto'g'ri bog'lanish raqami — 422
    r2 = client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket(message=f"Raqamim {me_phone} ishlamayapti"))
    row2 = next(x for x in client.get(f"{API}/superadmin/support/tickets", headers=auth_header(superadmin)).json()
                if x["id"] == r2.json()["id"])
    assert row2["about_phone"] is None
    assert client.post(f"{API}/support/tickets", headers=auth_header(me), json=ticket(contact="abc")).status_code == 422
    # Foydalanuvchiga about_phone/contact qaytmaydi
    assert "about_phone" not in client.get(f"{API}/support/tickets", headers=auth_header(me)).json()[0]
