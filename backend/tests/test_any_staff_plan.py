"""«Istalgan usta»: natija baza rejasiga bog'liq bo'lmasin (sql/084_any_staff_candidates.sql).

Bo'sh vaqt hisobi (slots_core) xizmatni qilmaydigan ustaga chaqirilsa "not_found" beradi. Avval u nomzodlar
saralangan so'rovning o'zida turardi: PostgreSQL statistikaga qarab goho uni hamma ustaga chaqirar va butun bron
"Usta yoki xizmat topilmadi" bo'lardi. Testlar so'rovni ataylab turli join tartiblarida ishlatadi.
"""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from tests.conftest import add_member, auth_header, create_business, new_phone
from tests.test_appointments import at
from tests.test_schedule import day_from_today, new_master, new_service


@pytest.fixture()
def biz(client, superadmin):
    return create_business(client, superadmin)


@pytest.fixture()
def eager():
    """Baza egasi ulanishi; har seed boshqa join tartibini beradi (GEQO, eng kichik tanlov). Oxirida hammasi qaytariladi."""
    eng = create_engine(get_settings().migration_database_url)
    with eng.connect() as c:
        c.execute(text("SET LOCAL geqo_threshold = 2"))
        c.execute(text("SET LOCAL geqo_pool_size = 2"))
        c.execute(text("SET LOCAL geqo_generations = 1"))
        yield c
        c.rollback()
    eng.dispose()


SEEDS = [i / 20 for i in range(20)]


def replan(conn, seed):
    conn.execute(text(f"SET LOCAL geqo_seed = {seed}"))
    conn.execute(text("DISCARD PLANS"))


def as_user(conn, tokens):
    conn.execute(text("SELECT set_config('app.user_id', :u, true)"), {"u": str(tokens["user"]["id"])})


def team(client, biz):
    """Bitta usta xizmatni qiladi, uchtasi — boshqa xizmatni."""
    target, other = new_service(client, biz, duration=30), new_service(client, biz, duration=60)
    others = [new_master(client, biz, other) for _ in range(3)]
    return target, new_master(client, biz, target), others, day_from_today(biz, 1)


def book(conn, biz, service, day, member=None):
    return conn.scalar(text("SELECT app.reception_book(:b, :m, :s, CAST(:t AS timestamptz), 'Mijoz', :p, NULL)"),
                       {"b": biz["id"], "m": member, "s": service["id"], "t": at(day, "10:00"), "p": new_phone()})


def test_booking_ignores_staff_who_do_not_do_the_service(client, biz, eager):
    target, master, _, day = team(client, biz)
    as_user(eager, biz["owner"])
    for seed in SEEDS:
        replan(eager, seed)
        undo = eager.begin_nested()
        appointment = book(eager, biz, target, day)
        assert eager.scalar(text("SELECT member_id FROM appointments WHERE id = :i"),
                            {"i": appointment}) == master["member"]["id"]
        undo.rollback()


def test_slots_ignore_staff_who_do_not_do_the_service(client, biz, eager):
    target, _, _, day = team(client, biz)
    as_user(eager, biz["owner"])
    for seed in SEEDS:
        replan(eager, seed)
        rows = eager.execute(text("SELECT slot_time, free_staff FROM app.any_staff_slots(:b, :s, :d, 30)"),
                             {"b": biz["id"], "s": target["id"], "d": day}).all()
        assert rows and {r.free_staff for r in rows} == {1}


def test_waitlist_offer_is_not_lost(client, biz, eager):
    """Navbat xatoni yutib yuborardi: mos usta bo'sh bo'lsa ham mijozga taklif bormasdi."""
    target, master, _, day = team(client, biz)
    as_user(eager, biz["owner"])
    cid = eager.scalar(text("INSERT INTO business_clients (business_id, full_name, phone) VALUES (:b, 'Navbat', :p) "
                            "RETURNING id"), {"b": biz["id"], "p": new_phone()})
    eager.execute(text("INSERT INTO waitlist_entries (business_id, client_id, service_id, date_from, date_to) "
                       "VALUES (:b, :c, :s, :d, :d)"), {"b": biz["id"], "c": cid, "s": target["id"], "d": day})
    for seed in SEEDS:
        replan(eager, seed)
        undo = eager.begin_nested()
        eager.execute(text("SELECT app.waitlist_scan(:b)"), {"b": biz["id"]})
        row = eager.execute(text("SELECT status, offered_member_id FROM waitlist_entries WHERE client_id = :c"),
                            {"c": cid}).one()
        assert tuple(row) == ("offered", master["member"]["id"]), seed
        undo.rollback()


def test_real_absence_is_still_reported(client, biz, eager):
    """Haqiqatan usta yo'q — "topilmadi"; usta bor, lekin band — "vaqt band". Ikkisi adashmaydi."""
    target, master, others, day = team(client, biz)
    nobody = new_service(client, biz)                                  # hech kim qilmaydi
    as_user(eager, biz["owner"])

    def state(service, member=None):
        with pytest.raises(DBAPIError) as e, eager.begin_nested():
            book(eager, biz, service, day, member)
        return e.value.orig.sqlstate
    assert state(nobody) == "P0002"
    assert state(target, others[0]["member"]["id"]) == "P0002"         # tanlangan usta bu xizmatni qilmaydi
    book(eager, biz, target, day)
    assert state(target) == "23P01"                                    # yagona usta endi band


def test_api_messages(client, biz):
    target, master, _, day = team(client, biz)
    nobody, rec = new_service(client, biz), add_member(client, biz, "receptionist")

    def post(service):
        return client.post(f"/api/v1/businesses/{biz['id']}/reception/appointments", headers=auth_header(rec["tokens"]),
                           json={"service_id": service["id"], "starts_at": at(day, "10:00"), "client_name": "Ali Valiyev",
                                 "client_phone": new_phone()})
    r = post(target)
    assert r.status_code == 201 and r.json()["member_id"] == master["member"]["id"]
    assert post(target).status_code == 409
    r = post(nobody)
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_found"
    # Usta nofaol qilingach — nomzod emas
    client.patch(f"/api/v1/businesses/{biz['id']}/members/{master['member']['id']}", headers=auth_header(biz["owner"]),
                 json={"is_active": False})
    assert post(target).status_code == 404
