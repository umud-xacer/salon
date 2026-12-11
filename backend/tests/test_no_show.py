""""Kelmadi" (no_show) qoidalari va hisobotdagi "Kelmagan"/"Yopilmagan" (TZ 2026-12-11).

Muammo: vaqti o'tgan, lekin hech kim yakuniy holat bosmagan bron hisobotda "Bronlar"ga kirardi, "Kelmagan"ga emas
(Jasur Tursunov: Bronlar 1, Bajarilgan 0, Kelmagan 0).
"""
from datetime import date, timedelta

from sqlalchemy import text

from tests.conftest import auth_header
from tests.test_confirm_followup import admin  # noqa: F401  (fixture)
from tests.test_finance import biz, book, ctx, h, today, url  # noqa: F401  (fixture)


def move(admin, appointment_id: int, start_min: int, length_min: int = 60):
    """Bronni hozirgi vaqtga nisbatan siljitish (test uchun): start_min < 0 — o'tmishda."""
    with admin.begin() as c:
        c.execute(text("UPDATE appointments SET starts_at = now() + make_interval(mins => :s), "
                       "ends_at = now() + make_interval(mins => :s + :l) WHERE id = :a"),
                  {"a": appointment_id, "s": start_min, "l": length_min})


def status(client, biz, headers, appointment_id, value):
    return client.patch(url(biz, f"appointments/{appointment_id}/status"), headers=headers, json={"status": value})


def staff_row(client, biz):
    f = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    t = (date.fromisoformat(today()) + timedelta(days=2)).isoformat()
    r = client.get(url(biz, "reports"), headers=auth_header(biz["owner"]), params={"date_from": f, "date_to": t})
    assert r.status_code == 200, r.text
    d = r.json()
    (row,) = d["staff"]
    return row, d["bookings"]


def test_no_show_only_after_start_and_not_after_arrival(client, biz, ctx, admin):
    a = book(client, biz, ctx, "10:00", status="confirmed")       # ertaga — hali boshlanmagan
    r = status(client, biz, h(ctx), a["id"], "no_show")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "too_early"

    move(admin, a["id"], -5)
    arrived = client.post(url(biz, f"appointments/{a['id']}/arrived"), headers=h(ctx), json={"arrived": True})
    assert arrived.status_code == 200, arrived.text
    r = status(client, biz, h(ctx), a["id"], "no_show")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "client_arrived"

    # Belgi olib tashlangach — mumkin
    client.post(url(biz, f"appointments/{a['id']}/arrived"), headers=h(ctx), json={"arrived": False})
    r = status(client, biz, h(ctx), a["id"], "no_show")
    assert r.status_code == 200 and r.json()["status"] == "no_show"


def test_started_visit_cannot_become_no_show(client, biz, ctx, admin):
    a = book(client, biz, ctx, "10:00", status="in_progress")
    move(admin, a["id"], -5)
    r = status(client, biz, h(ctx), a["id"], "no_show")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_changeable"


def test_master_marks_own_no_show_and_only_manager_undoes(client, biz, ctx, admin):
    a = book(client, biz, ctx, "10:00", status="confirmed")
    move(admin, a["id"], -30)
    master = auth_header(ctx["master"]["tokens"])
    assert status(client, biz, master, a["id"], "no_show").status_code == 200

    assert status(client, biz, master, a["id"], "confirmed").status_code == 404     # usta qaytara olmaydi
    r = status(client, biz, h(ctx), a["id"], "confirmed")                          # qabulxona (manage) — qaytaradi
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    with admin.begin() as c:
        actions = c.scalars(text("SELECT action FROM audit_logs WHERE entity_type = 'appointment' AND entity_id = :a "
                                 "ORDER BY id"), {"a": a["id"]}).all()
    assert "no_show_undo" in actions


def test_report_counts_overdue_as_no_show_and_unclosed_separately(client, biz, ctx, admin):
    marked = book(client, biz, ctx, "09:00", status="confirmed")
    move(admin, marked["id"], -300)
    assert status(client, biz, h(ctx), marked["id"], "no_show").status_code == 200

    overdue = book(client, biz, ctx, "10:00", status="confirmed")              # hech kim hech narsa bosmagan
    move(admin, overdue["id"], -200)

    came = book(client, biz, ctx, "11:00", status="confirmed")                 # keldi, lekin yopilmagan
    move(admin, came["id"], -130)
    client.post(url(biz, f"appointments/{came['id']}/arrived"), headers=h(ctx), json={"arrived": True})

    started = book(client, biz, ctx, "12:00", status="in_progress")            # boshlangan, yakunlanmagan
    move(admin, started["id"], -70)

    book(client, biz, ctx, "14:00", status="confirmed")                        # kelajakda — hech biriga kirmaydi
    done = book(client, biz, ctx, "15:00", status="completed")
    move(admin, done["id"], -400)

    cancelled = book(client, biz, ctx, "16:00", status="confirmed")
    assert client.post(f"/api/v1/appointments/{cancelled['id']}/cancel", headers=auth_header(biz["owner"]),
                       json={"reason": None}).status_code == 200

    row, bk = staff_row(client, biz)
    # Yakunlangan, to'lovi tasdiqlanmagan — "Bajarilgan"ga emas, "To'lov kutilmoqda"ga (sql/080)
    assert row["bookings"] == 6 and row["completed"] == 0 and row["awaiting_payment"] == 1
    assert (row["no_show"], row["no_show_unmarked"]) == (2, 1)
    assert row["unclosed"] == 2 and row["cancelled"] == 1
    assert (bk["no_show"], bk["no_show_unmarked"], bk["unclosed"]) == (2, 1, 2)
    assert bk["by_status"]["no_show"] == 1                     # holatlar ro'yxati o'zgarmaydi (haqiqiy holat)

    # Excel: xodimlar varag'ida yangi ustunlar
    import io
    from openpyxl import load_workbook
    f = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    r = client.get(url(biz, "reports/export.xlsx"), headers=auth_header(biz["owner"]),
                   params={"date_from": f, "date_to": today()})
    ws = load_workbook(io.BytesIO(r.content))["Xodimlar"]
    head = [c.value for c in ws[1]]
    assert head[3:7] == ["Kelmagan", "shundan belgilanmagan", "Yopilmagan", "Bekor qilingan"]
