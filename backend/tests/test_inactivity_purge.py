"""2 oy faolsizlik (sql/099): ogohlantirish, 7 kundan keyin tozalash; kirish yoki sessiya yangilanishi bekor qiladi."""
import pytest
from sqlalchemy import text

from app import worker
from app.core.config import get_settings
from app.db.session import api_session
from tests.conftest import add_member, create_business, new_phone, otp_login
from tests.test_superadmin_bot import MAIN, link, owner_db, tgm  # noqa: F401
from tests.test_social_auth import bot  # noqa: F401


def q(owner_db, sql, **p):
    with owner_db.begin() as c:
        r = c.execute(text(sql), p)
        return r.mappings().all() if r.returns_rows else []


def age_people(owner_db, uids, days=61):
    q(owner_db, f"UPDATE users SET last_seen_at = now() - interval '{days} days' WHERE id = ANY(:u)", u=list(uids))


def age_business(owner_db, ids, days=90):
    q(owner_db, f"UPDATE businesses SET created_at = now() - interval '{days} days' WHERE id = ANY(:b)", b=list(ids))


def shift_warning(owner_db, *, biz=None, user=None, days=8):
    if biz:
        q(owner_db, f"UPDATE businesses SET inactivity_warned_at = now() - interval '{days} days' WHERE id = :b", b=biz)
    if user:
        q(owner_db, f"UPDATE users SET inactivity_warned_at = now() - interval '{days} days' WHERE id = :u", u=user)


def members_of(owner_db, bid):
    return [r["user_id"] for r in q(owner_db, "SELECT user_id FROM business_members WHERE business_id = :b", b=bid)]


def exists(owner_db, bid):
    return bool(q(owner_db, "SELECT 1 FROM businesses WHERE id = :b", b=bid))


def status(owner_db, uid):
    return q(owner_db, "SELECT status::text, phone, full_name FROM users WHERE id = :u", u=uid)[0]


@pytest.fixture()
def dead_chain(client, superadmin, owner_db):  # noqa: F811
    """Bosh + filial, direktor va 2 xodim; hech kim 61 kundan beri kirmagan."""
    head = create_business(client, superadmin)
    branch = create_business(client, superadmin)
    q(owner_db, "UPDATE businesses SET parent_id = :h WHERE id = :b", h=head["id"], b=branch["id"])
    staff = add_member(client, head, "staff")
    rec = add_member(client, branch, "receptionist")
    people = set(members_of(owner_db, head["id"]) + members_of(owner_db, branch["id"]))
    age_people(owner_db, people)
    age_business(owner_db, [head["id"], branch["id"]])
    return {"head": head, "branch": branch, "staff": staff, "rec": rec, "people": people}


def test_login_and_refresh_count_as_activity(client, owner_db):  # noqa: F811
    t = otp_login(client, new_phone())
    uid = t["user"]["id"]
    age_people(owner_db, [uid])
    shift_warning(owner_db, user=uid, days=1)
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]})
    assert r.status_code == 200, r.text
    row = q(owner_db, "SELECT last_seen_at > now() - interval '1 minute' AS fresh, inactivity_warned_at FROM users WHERE id = :u", u=uid)[0]
    assert row["fresh"] and row["inactivity_warned_at"] is None        # sessiya yangilandi — faol, ogohlantirish bekor


def test_business_warned_then_purged_with_its_people(client, superadmin, owner_db, dead_chain, tgm):  # noqa: F811
    chat = link(client, MAIN)
    head, branch = dead_chain["head"]["id"], dead_chain["branch"]["id"]
    # Xodim boshqa (faol) muassasada ham ishlaydi — uning hisobi qolishi kerak
    other = create_business(client, superadmin)
    shared_phone = q(owner_db, "SELECT phone FROM users WHERE id = :u", u=dead_chain["staff"]["tokens"]["user"]["id"])[0]["phone"]
    from tests.conftest import auth_header
    r = client.post(f"/api/v1/businesses/{other['id']}/members", headers=auth_header(other["owner"]),
                    json={"phone": shared_phone, "full_name": "Ikki joyda", "role": "staff"})
    assert r.status_code == 201, r.text
    shared = dead_chain["staff"]["tokens"]["user"]["id"]
    q(owner_db, "UPDATE users SET last_seen_at = now() - interval '61 days' WHERE id = :u", u=shared)

    out = worker.inactivity(force=True)
    assert out["business_warned"] >= 1 and exists(owner_db, head) and exists(owner_db, branch)
    note = q(owner_db, "SELECT count(DISTINCT user_id) AS n FROM notifications WHERE type = 'inactivity_warning' AND business_id = :b", b=head)
    assert note[0]["n"] == len(dead_chain["people"])
    assert any(f"#{head})" in t and "Muassasa ogohlantirildi" in t for t in tgm.texts(chat))
    assert branch not in [r["business_id"] for r in q(owner_db, "SELECT * FROM app.inactive_businesses(60, 7)")]  # filial alohida emas

    worker.inactivity(force=True)                                        # 7 kun o'tmagan — tegilmaydi, qayta ogohlantirmaydi
    assert exists(owner_db, head)
    assert q(owner_db, "SELECT count(*) AS n FROM notifications WHERE type = 'inactivity_warning' AND business_id = :b", b=head)[0]["n"] \
        == note[0]["n"]

    shift_warning(owner_db, biz=head)
    out = worker.inactivity(force=True)
    assert out["business_purged"] >= 1
    assert not exists(owner_db, head) and not exists(owner_db, branch)
    for uid in dead_chain["people"] - {shared}:
        st = status(owner_db, uid)
        assert st["status"] == "deleted" and st["phone"].startswith("+9980") and st["full_name"] == ""
    assert status(owner_db, shared)["status"] == "active"                # boshqa muassasada ishlaydi
    assert exists(owner_db, other["id"])
    assert any(f"#{head}" in t and "Muassasa o'chirildi" in t for t in tgm.texts(chat))


def test_any_member_login_saves_business(client, owner_db, dead_chain):  # noqa: F811
    head = dead_chain["head"]["id"]
    worker.inactivity(force=True)
    shift_warning(owner_db, biz=head)
    # Ogohlantirishdan keyin filialning qabulxonasi kirdi
    q(owner_db, "UPDATE users SET last_seen_at = now() WHERE id = :u", u=dead_chain["rec"]["tokens"]["user"]["id"])
    worker.inactivity(force=True)
    assert exists(owner_db, head) and exists(owner_db, dead_chain["branch"]["id"])
    # Lekin u yana 61 kun kirmasa — qayta ogohlantirish (eski ogohlantirish kirishdan oldin bo'lgan — hisobga olinmaydi)
    shift_warning(owner_db, biz=head, days=70)
    age_people(owner_db, [dead_chain["rec"]["tokens"]["user"]["id"]])
    rows = {r["business_id"]: r for r in q(owner_db, "SELECT * FROM app.inactive_businesses(60, 7)")}
    assert rows[head]["stage"] == "warn"


def test_client_and_staff_accounts(client, superadmin, owner_db):  # noqa: F811
    c = otp_login(client, new_phone(), "Faolsiz Mijoz")["user"]["id"]
    biz = create_business(client, superadmin)
    staff = add_member(client, biz, "staff")["tokens"]["user"]["id"]
    owner = biz["owner"]["user"]["id"]
    sa = superadmin["user"]["id"]
    age_people(owner_db, [c, staff, owner, sa])

    due = {r["user_id"]: r for r in q(owner_db, "SELECT * FROM app.inactive_users(60, 7)")}
    assert c in due and staff in due and due[staff]["is_staff"]
    assert owner not in due and sa not in due                          # direktor — muassasa qoidasi; Super Admin — hech qachon

    worker.inactivity(force=True)
    assert q(owner_db, "SELECT count(*) AS n FROM notifications WHERE user_id = :u AND type = 'inactivity_warning'", u=c)[0]["n"] == 1
    assert status(owner_db, c)["status"] == "active"
    shift_warning(owner_db, user=c)
    shift_warning(owner_db, user=staff)
    worker.inactivity(force=True)
    assert status(owner_db, c)["status"] == "deleted" and status(owner_db, staff)["status"] == "deleted"
    assert not q(owner_db, "SELECT 1 FROM business_members WHERE user_id = :u AND is_active", u=staff)
    assert exists(owner_db, biz["id"])                                  # muassasa joyida (direktor yaqinda faol edi)
    assert status(owner_db, owner)["status"] == "active" and status(owner_db, sa)["status"] == "active"
    q(owner_db, "UPDATE users SET last_seen_at = now() WHERE id = ANY(:u)", u=[owner, sa])


def test_purge_switch_off_only_warns(client, owner_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "inactivity_purge_enabled", False)
    c = otp_login(client, new_phone())["user"]["id"]
    age_people(owner_db, [c])
    worker.inactivity(force=True)
    shift_warning(owner_db, user=c)
    worker.inactivity(force=True)
    assert status(owner_db, c)["status"] == "active"


def test_functions_closed_to_api(client):
    t = otp_login(client, new_phone())
    for sql in ("SELECT * FROM app.inactive_users(60, 7)", "SELECT app.purge_user(1, 'x')",
                "SELECT app.purge_business(1, 60, 7)", "SELECT app.delete_business_core(1)"):
        with api_session(t["user"]["id"]) as db:
            with pytest.raises(Exception, match="permission denied"):
                db.execute(text(sql))


@pytest.fixture()
def sent(monkeypatch):
    """Asosiy bot (@ChronixUzBot) xabarlari: chat -> matnlar."""
    from app.services import telegram_bot
    box: dict[int, list[str]] = {}

    def fake(chat_id, text_, reply_markup=None, *, raise_blocked=False):
        box.setdefault(chat_id, []).append(text_)
        return True
    monkeypatch.setattr(telegram_bot, "send_message", fake)
    return box


_chat = iter(range(880_000_001, 880_999_999))


def tg_link(owner_db, uid):
    chat = next(_chat)
    q(owner_db, "INSERT INTO user_identities (user_id, provider, subject, chat_id) VALUES (:u, 'telegram', :s, :c)",
      u=uid, s=str(chat), c=chat)
    return chat


def test_staff_warning_and_purge_reach_all_three(client, superadmin, owner_db, tgm, sent):  # noqa: F811
    admin_chat = link(client, MAIN)
    biz = create_business(client, superadmin)
    owner = biz["owner"]["user"]["id"]
    staff = add_member(client, biz, "staff")["tokens"]["user"]["id"]
    owner_chat, staff_chat = tg_link(owner_db, owner), tg_link(owner_db, staff)
    name = q(owner_db, "SELECT full_name FROM users WHERE id = :u", u=staff)[0]["full_name"]
    age_people(owner_db, [staff])

    worker.inactivity(force=True)
    assert any("60 kundan beri kirilmagan" in t for t in sent[staff_chat])                 # o'zi
    assert any("xodimi" in t and name in t and "o'chiriladi" in t for t in sent[owner_chat])  # direktori
    assert any("Hisob ogohlantirildi" in t and name in t for t in tgm.texts(admin_chat))     # Super Admin

    shift_warning(owner_db, user=staff)
    worker.inactivity(force=True)
    assert status(owner_db, staff)["status"] == "deleted"
    assert any("hisobingiz va shaxsiy ma'lumotlaringiz o'chirildi" in t for t in sent[staff_chat])
    assert any("xodimi" in t and name in t and "o'chirildi" in t for t in sent[owner_chat])
    assert any("Hisob o'chirildi" in t and name in t for t in tgm.texts(admin_chat))


def test_business_purge_reaches_director_and_superadmin(client, owner_db, dead_chain, tgm, sent):  # noqa: F811
    admin_chat = link(client, MAIN)
    head = dead_chain["head"]
    director_chat = tg_link(owner_db, head["owner"]["user"]["id"])
    staff_chat = tg_link(owner_db, dead_chain["staff"]["tokens"]["user"]["id"])
    worker.inactivity(force=True)
    assert any("na direktor, na xodimlar kirmagan" in t for t in sent[director_chat])
    assert len(sent[staff_chat]) == 1                                  # muassasa xabari; alohida "xodim" xabari takrorlanmaydi
    assert any("Muassasa ogohlantirildi" in t and f"#{head['id']})" in t for t in tgm.texts(admin_chat))
    shift_warning(owner_db, biz=head["id"])
    worker.inactivity(force=True)
    assert not exists(owner_db, head["id"])
    assert any("o'chirildi" in t for t in sent[director_chat]) and any("o'chirildi" in t for t in sent[staff_chat])
    assert any("Muassasa o'chirildi" in t and f"#{head['id']}" in t for t in tgm.texts(admin_chat))
