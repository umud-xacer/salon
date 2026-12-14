"""Hisobotlar (direktor): davr bo'yicha pul, bronlar, xizmatlar, xodimlar, mijozlar va Excel eksport.

Huquq: 'finance.view'. Barcha sanalar biznesning o'z vaqt mintaqasida hisoblanadi.
Pul qoidasi kunlik kassa bilan bir xil: to'lov to'langan kuniga, qaytarish qaytarilgan kuniga yoziladi.
Oylik to'langanda u xarajatlarga avtomatik yoziladi (015_payroll.sql), shuning uchun alohida qo'shilmaydi.
"""
import io
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_permission
from app.schemas.reports import (BookingStats, CancelReasonRow, CategoryRow, ClientStats, DayRow, ExpenseRow, MethodRow, MoneyStats, ReportOut,
                                 ServiceRow, StaffRow, StaffTotals)
from app.services import cash_ledger

router = APIRouter(prefix="/businesses/{business_id}/reports", tags=["reports"])

_finance = require_permission("finance.view")

MAX_DAYS = 366
_TZ = "(SELECT timezone FROM businesses WHERE id = :b) z(timezone)"
# [f, t] oralig'idagi mahalliy kunlar: indeksdan foydalanish uchun ustun o'zgartirilmaydi
_IN = ("{col} >= CAST(:f AS timestamp) AT TIME ZONE z.timezone "
       "AND {col} < CAST(:t1 AS timestamp) AT TIME ZONE z.timezone")
_LOCAL_DAY = "CAST({col} AT TIME ZONE z.timezone AS date)"

# "Kelmagan" va "Yopilmagan" (TZ 2026-12-11). Bron vaqti TUGAGAN, lekin hech kim yakuniy holat bosmagan:
#  - "Mijoz keldi" belgisi yo'q faol bron (pending/confirmed) — mijoz kelmagan: "Kelmagan"ga qo'shiladi
#    ("belgilanmagan" sifatida alohida ham ko'rsatiladi);
#  - belgisi bor yoki boshlangan (in_progress) — mijoz kelgan, lekin bron yopilmagan: "Yopilmagan".
# Kutilayotgan (vaqti tugamagan) bron hech biriga kirmaydi. Ustunlar: ap.status, ap.over, ap.arrived.
_OVERDUE = "(status IN ('pending', 'confirmed') AND over AND NOT arrived)"
_UNCLOSED = "(over AND (status = 'in_progress' OR (status IN ('pending', 'confirmed') AND arrived)))"

# "To'lov qabul qilindi" (TZ 2026-12-11, sql/080): bajarilgan bron summalari (xizmatlar, bo'limlar, xodimlar, "Shu oy")
# faqat to'lov tasdiqlangandan keyin hisoblanadi — oylik (app.generate_payroll) bilan bir xil qoida.
# Yakunlangan, lekin to'lovi tasdiqlanmagan bronlar alohida sanaladi ("To'lov kutilmoqda").
_DONE = "(a.status = 'completed' AND a.payment_confirmed_at IS NOT NULL)"
_AWAITING = "(a.status = 'completed' AND a.payment_confirmed_at IS NULL)"


def _period(date_from: date = Query(), date_to: date = Query()) -> tuple[date, date]:
    if date_to < date_from or (date_to - date_from).days >= MAX_DAYS:
        raise HTTPException(422, detail={"code": "invalid_period", "message": "Davr noto'g'ri (ko'pi bilan 1 yil)"})
    return date_from, date_to


def _params(business_id: int, f: date, t: date) -> dict:
    return {"b": business_id, "f": f, "t": t, "t1": t + timedelta(days=1)}


def _money(db: Session, p: dict) -> tuple[int, int, int]:
    """(tushum, qaytarish, xarajat) davr uchun."""
    row = db.execute(text(f"""
        SELECT coalesce(sum(amount) FILTER (WHERE {_IN.format(col="paid_at")}), 0)::bigint AS income,
               coalesce(sum(amount) FILTER (WHERE {_IN.format(col="refunded_at")}), 0)::bigint AS refunds
          FROM payments CROSS JOIN {_TZ}
         WHERE business_id = :b AND (({_IN.format(col="paid_at")}) OR ({_IN.format(col="refunded_at")}))
    """), p).mappings().one()
    expenses = db.scalar(text("SELECT coalesce(sum(amount), 0)::bigint FROM expenses "
                              "WHERE business_id = :b AND spent_at BETWEEN :f AND :t"), p)
    return row["income"], row["refunds"], expenses


def staff_rows(db: Session, p: dict, member_id: int | None = None) -> list[StaffRow]:
    """Xodimlar jadvali (hisobot) va xodimning o'z "Shu oy" kartasi (/my-earnings) — bitta formula.
    member_id berilsa — faqat shu xodim (RLS baribir faqat ko'rinadigan bronlarni beradi)."""
    in_period = _IN.format(col="a.starts_at")
    # Xodimlar: bronlar soni — bronning mutaxassisi bo'yicha; tushum — xizmatni BAJARGAN ijrochi bo'yicha
    # (oylikdagi app.generate_payroll bilan bir xil qoida): bron summasi (chegirmadan keyin) qatorlar narxiga
    # mutanosib bo'linadi, "Muassasa hisobiga" qatorlar hech kimga yozilmaydi, qatorsiz eski bron — mutaxassisga.
    rows = db.execute(text(f"""
        WITH ap AS (
            SELECT a.id, a.member_id, a.status, (a.total_price - a.discount) AS net, a.total_price AS gross_total,
                   a.ends_at < now() AS over, a.checked_in_at IS NOT NULL AS arrived,
                   {_DONE} AS done, {_AWAITING} AS awaiting
              FROM appointments a CROSS JOIN {_TZ}
             WHERE a.business_id = :b AND {in_period}
        ), ln AS (
            SELECT ap.id, ap.net, coalesce(l.member_id, ap.member_id) AS member_id, l.house, l.price,
                   sum(l.price) OVER (PARTITION BY ap.id) AS lines_total
              FROM ap JOIN appointment_services l ON l.appointment_id = ap.id
             WHERE ap.done
        ), rev AS (
            -- gross — xizmat narxi (chegirmasiz), amount — chegirmadan keyingi ulush; farqi = chegirma ulushi
            SELECT member_id, net::numeric * price / lines_total AS amount, price::numeric AS gross, 1 AS lines
              FROM ln WHERE NOT house AND lines_total > 0
            UNION ALL
            SELECT ap.member_id, ap.net::numeric, ap.gross_total::numeric, 0 FROM ap
             WHERE ap.done
               AND NOT EXISTS (SELECT 1 FROM appointment_services l WHERE l.appointment_id = ap.id)
        ), visits AS (
            SELECT member_id,
                   count(*) FILTER (WHERE status <> 'cancelled') AS bookings,
                   count(*) FILTER (WHERE done) AS completed,              -- to'lovi tasdiqlangan
                   count(*) FILTER (WHERE status = 'no_show' OR {_OVERDUE}) AS no_show,
                   count(*) FILTER (WHERE {_OVERDUE}) AS no_show_unmarked,
                   count(*) FILTER (WHERE {_UNCLOSED}) AS unclosed,
                   count(*) FILTER (WHERE status = 'cancelled') AS cancelled,
                   count(*) FILTER (WHERE awaiting) AS awaiting_payment
              FROM ap GROUP BY member_id
        ), earned AS (
            SELECT member_id, round(sum(amount))::bigint AS revenue, round(sum(gross))::bigint AS gross,
                   sum(lines)::int AS services
              FROM rev GROUP BY member_id
        )
        SELECT m.id AS member_id, coalesce(u.full_name, 'Xodim') AS name,
               coalesce(v.bookings, 0) AS bookings, coalesce(v.completed, 0) AS completed,
               coalesce(v.no_show, 0) AS no_show, coalesce(v.no_show_unmarked, 0) AS no_show_unmarked,
               coalesce(v.unclosed, 0) AS unclosed, coalesce(v.cancelled, 0) AS cancelled,
               coalesce(v.awaiting_payment, 0) AS awaiting_payment,
               coalesce(e.revenue, 0) AS revenue,
               coalesce(e.services, 0) AS services, coalesce(e.gross, 0) AS gross,
               -- Oylik foizi (member_compensation): RLS — faqat payroll.manage/staff.manage ko'radi, aks holda NULL
               nullif(mc.commission_percent, 0)::float AS commission_percent
          FROM visits v FULL JOIN earned e ON e.member_id = v.member_id
          JOIN business_members m ON m.id = coalesce(v.member_id, e.member_id)
          LEFT JOIN users u ON u.id = m.user_id
          LEFT JOIN member_compensation mc ON mc.member_id = m.id
         WHERE (CAST(:only AS BIGINT) IS NULL OR m.id = :only)
         ORDER BY revenue DESC, completed DESC, name
    """), {**p, "only": member_id}).mappings()

    out = []
    for x in rows:
        row = StaffRow(**x, discount=max(0, x["gross"] - x["revenue"]))
        if row.commission_percent:
            row.commission = round(row.revenue * row.commission_percent / 100)
        out.append(row)
    return out


def build_report(db: Session, business_id: int, f: date, t: date) -> ReportOut:
    p = _params(business_id, f, t)
    income, refunds, expenses = _money(db, p)
    length = (t - f).days + 1
    prev_income, prev_refunds, prev_expenses = _money(
        db, _params(business_id, f - timedelta(days=length), f - timedelta(days=1)))

    methods = db.execute(text(f"""
        SELECT method::text AS method,
               coalesce(sum(amount) FILTER (WHERE {_IN.format(col="paid_at")}), 0)::bigint AS income,
               coalesce(sum(amount) FILTER (WHERE {_IN.format(col="refunded_at")}), 0)::bigint AS refunds
          FROM payments CROSS JOIN {_TZ}
         WHERE business_id = :b AND (({_IN.format(col="paid_at")}) OR ({_IN.format(col="refunded_at")}))
         GROUP BY method ORDER BY income DESC, method
    """), p).mappings()

    expense_rows = db.execute(text("""
        SELECT coalesce(c.name, 'Toifasiz') AS name, sum(e.amount)::bigint AS amount
          FROM expenses e LEFT JOIN expense_categories c ON c.id = e.category_id
         WHERE e.business_id = :b AND e.spent_at BETWEEN :f AND :t
         GROUP BY 1 ORDER BY 2 DESC, 1
    """), p).mappings()

    in_period = _IN.format(col="a.starts_at")
    statuses = {r["status"]: r["n"] for r in db.execute(text(f"""
        SELECT a.status::text AS status, count(*) AS n FROM appointments a CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} GROUP BY 1
    """), p).mappings()}
    sources = {r["source"]: r["n"] for r in db.execute(text(f"""
        SELECT a.source::text AS source, count(*) AS n FROM appointments a CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND a.status <> 'cancelled' GROUP BY 1
    """), p).mappings()}
    tail = db.execute(text(f"""
        SELECT count(*) FILTER (WHERE {_OVERDUE}) AS overdue, count(*) FILTER (WHERE {_UNCLOSED}) AS unclosed
          FROM (SELECT a.status, a.ends_at < now() AS over, a.checked_in_at IS NOT NULL AS arrived
                  FROM appointments a CROSS JOIN {_TZ} WHERE a.business_id = :b AND {in_period}) ap
    """), p).mappings().one()
    done = db.execute(text(f"""
        SELECT count(*) FILTER (WHERE {_DONE}) AS n,
               coalesce(sum(a.total_price - a.discount) FILTER (WHERE {_DONE}), 0)::bigint AS revenue,
               count(*) FILTER (WHERE {_AWAITING}) AS awaiting,
               coalesce(sum(a.total_price - a.discount) FILTER (WHERE {_AWAITING}), 0)::bigint AS awaiting_sum
          FROM appointments a CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND a.status = 'completed'
    """), p).mappings().one()

    # "Xizmatlar" jadvali (chegirmasiz narxlar) va "Xodimlar" summasini solishtirish uchun jami ko'rsatkichlar
    lines_tot = db.execute(text(f"""
        SELECT coalesce(sum(s.price), 0)::bigint AS gross,
               coalesce(sum(s.price) FILTER (WHERE s.house), 0)::bigint AS house
          FROM appointment_services s JOIN appointments a ON a.id = s.appointment_id CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND {_DONE}
    """), p).mappings().one()
    services = db.execute(text(f"""
        SELECT s.service_name AS name, max(nullif(btrim(sv.name_ru), '')) AS name_ru,
               count(*) AS count, sum(s.price)::bigint AS revenue
          FROM appointment_services s JOIN appointments a ON a.id = s.appointment_id
          LEFT JOIN services sv ON sv.id = s.service_id CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND {_DONE}
         GROUP BY s.service_name ORDER BY revenue DESC, count DESC, name LIMIT 20
    """), p).mappings()

    # Bo'limlar: xizmatlar bilan bir xil qoida (bajarilgan bronlar), faqat xizmat bo'limi bo'yicha guruhlangan
    categories = db.execute(text(f"""
        SELECT sc.id AS category_id, sc.name, nullif(btrim(sc.name_ru), '') AS name_ru,
               count(*) AS count, sum(s.price)::bigint AS revenue
          FROM appointment_services s JOIN appointments a ON a.id = s.appointment_id
          LEFT JOIN services sv ON sv.id = s.service_id
          LEFT JOIN service_categories sc ON sc.id = sv.category_id CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND {_DONE}
         GROUP BY sc.id, sc.name, sc.name_ru ORDER BY revenue DESC, count DESC, sc.name NULLS LAST
    """), p).mappings()

    # Sabab matni bron paytidagicha saqlanadi (ro'yxatdan o'chirilgan sabab ham hisobotda qoladi)
    cancel_reasons = db.execute(text(f"""
        SELECT nullif(btrim(a.cancel_reason), '') AS reason, count(*) AS count
          FROM appointments a CROSS JOIN {_TZ}
         WHERE a.business_id = :b AND {in_period} AND a.status = 'cancelled'
         GROUP BY 1 ORDER BY count DESC, reason NULLS LAST LIMIT 20
    """), p).mappings()

    clients = db.execute(text(f"""
        WITH seen AS (
            -- Ismi so'ralmagan mijozlar bitta umumiy yozuvda (sql/092): har tashrifi — alohida yangi mijoz
            SELECT DISTINCT a.client_id, c.is_walk_in, CASE WHEN c.is_walk_in THEN a.id END AS visit
              FROM appointments a JOIN business_clients c ON c.id = a.client_id CROSS JOIN {_TZ}
             WHERE a.business_id = :b AND {in_period} AND a.status <> 'cancelled'
        )
        SELECT count(*) AS total,
               count(*) FILTER (WHERE seen.is_walk_in OR NOT EXISTS (
                   SELECT 1 FROM appointments o CROSS JOIN {_TZ}
                    WHERE o.business_id = :b AND o.client_id = seen.client_id AND o.status <> 'cancelled'
                      AND o.starts_at < CAST(:f AS timestamp) AT TIME ZONE z.timezone)) AS new
          FROM seen
    """), p).mappings().one()

    daily = db.execute(text(f"""
        WITH days AS (SELECT CAST(d AS date) AS day FROM generate_series(CAST(:f AS date), CAST(:t AS date), '1 day') d),
        pay AS (
            SELECT {_LOCAL_DAY.format(col="paid_at")} AS day, sum(amount) AS income FROM payments CROSS JOIN {_TZ}
             WHERE business_id = :b AND {_IN.format(col="paid_at")} GROUP BY 1),
        ref AS (
            SELECT {_LOCAL_DAY.format(col="refunded_at")} AS day, sum(amount) AS refunds FROM payments CROSS JOIN {_TZ}
             WHERE business_id = :b AND {_IN.format(col="refunded_at")} GROUP BY 1),
        exp AS (
            SELECT spent_at AS day, sum(amount) AS expenses FROM expenses
             WHERE business_id = :b AND spent_at BETWEEN :f AND :t GROUP BY 1),
        bk AS (
            SELECT {_LOCAL_DAY.format(col="a.starts_at")} AS day, count(*) AS bookings
              FROM appointments a CROSS JOIN {_TZ}
             WHERE a.business_id = :b AND {in_period} AND a.status <> 'cancelled' GROUP BY 1)
        SELECT days.day AS date, coalesce(pay.income, 0)::bigint AS income, coalesce(ref.refunds, 0)::bigint AS refunds,
               coalesce(exp.expenses, 0)::bigint AS expenses, coalesce(bk.bookings, 0)::int AS bookings
          FROM days LEFT JOIN pay USING (day) LEFT JOIN ref USING (day) LEFT JOIN exp USING (day)
          LEFT JOIN bk USING (day)
         ORDER BY days.day
    """), p).mappings()

    staff = staff_rows(db, p)
    total = sum(statuses.values())
    return ReportOut(
        date_from=f, date_to=t, ledger=cash_ledger.totals(db, business_id, f, t),
        money=MoneyStats(income=income, refunds=refunds, net_income=income - refunds, expenses=expenses,
                         profit=income - refunds - expenses,
                         prev_net_income=prev_income - prev_refunds,
                         prev_profit=prev_income - prev_refunds - prev_expenses),
        methods=[MethodRow(**m) for m in methods],
        expenses_by_category=[ExpenseRow(**e) for e in expense_rows],
        bookings=BookingStats(total=total, by_status=statuses, by_source=sources, completed=done["n"],
                              completed_revenue=done["revenue"],
                              awaiting_payment=done["awaiting"], awaiting_payment_sum=done["awaiting_sum"],
                              avg_check=done["revenue"] // done["n"] if done["n"] else 0,
                              no_show=statuses.get("no_show", 0) + tail["overdue"], no_show_unmarked=tail["overdue"],
                              unclosed=tail["unclosed"],
                              cancel_rate=round(100 * statuses.get("cancelled", 0) / total, 1) if total else 0.0),
        services=[ServiceRow(**s) for s in services],
        categories=[CategoryRow(**c) for c in categories],
        staff=staff,
        staff_totals=StaffTotals(services_gross=lines_tot["gross"], house_gross=lines_tot["house"],
                                 gross=sum(x.gross for x in staff), revenue=sum(x.revenue for x in staff)),
        cancel_reasons=[CancelReasonRow(**c) for c in cancel_reasons],
        clients=ClientStats(total=clients["total"], new=clients["new"], returning=clients["total"] - clients["new"]),
        daily=[DayRow(**d) for d in daily],
    )


@router.get("", response_model=ReportOut)
def report(period: tuple[date, date] = Depends(_period), business_id: int = Depends(_finance),
           db: Session = Depends(get_db)):
    return build_report(db, business_id, *period)


@router.get("/export.xlsx")
def export(period: tuple[date, date] = Depends(_period), business_id: int = Depends(_finance),
           db: Session = Depends(get_db)):
    from app.services.report_excel import build_workbook   # og'ir kutubxona faqat kerak bo'lganda

    f, t = period
    r = build_report(db, business_id, f, t)
    payments = db.execute(text(f"""
        SELECT p.paid_at AT TIME ZONE z.timezone AS paid_at, c.full_name AS client, p.method::text AS method,
               p.amount, p.status::text AS status, p.refunded_at AT TIME ZONE z.timezone AS refunded_at,
               p.refund_reason, u.full_name AS received_by
          FROM payments p
          LEFT JOIN business_clients c  ON c.id = p.client_id
          LEFT JOIN business_members m  ON m.id = p.received_by
          LEFT JOIN users u             ON u.id = m.user_id
         CROSS JOIN {_TZ}
         WHERE p.business_id = :b AND (({_IN.format(col="p.paid_at")}) OR ({_IN.format(col="p.refunded_at")}))
         ORDER BY p.paid_at
    """), _params(business_id, f, t)).mappings().all()
    name = db.scalar(text("SELECT name FROM businesses WHERE id = :b"), {"b": business_id})
    tz = ZoneInfo(db.scalar(text("SELECT timezone FROM businesses WHERE id = :b"), {"b": business_id}))
    visits = [(v.starts_at.astimezone(tz).replace(tzinfo=None), v) for v in reversed(cash_ledger.visits(db, business_id, f, t))]
    data = build_workbook(name, r, payments, visits)
    filename = f"hisobot_{f.isoformat()}_{t.isoformat()}.xlsx"
    return StreamingResponse(io.BytesIO(data),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{filename}"'})


# ─── Xodimning o'zi: "Shu oy" — summa qanday hisoblangani (TZ 2026-12-11) ────────────────────────
# Hisobotdagi "Xodimlar summasi tafsiloti" bilan aynan bir formula (staff_rows): xizmatlar narxi − chegirma = summa,
# summa × oylik foizi = xodimga (taxminiy). RLS: xodim faqat o'z bronlari va o'z stavkasini ko'radi.
my_router = APIRouter(prefix="/businesses/{business_id}", tags=["reports"])


class MyEarningsOut(BaseModel):
    date_from: date
    date_to: date
    completed: int
    awaiting_payment: int = 0         # yakunlangan, lekin to'lovi hali tasdiqlanmagan (summaga kirmagan)
    services: int
    gross: int
    discount: int
    revenue: int
    commission_percent: float | None
    commission: int | None


@my_router.get("/my-earnings", response_model=MyEarningsOut)
def my_earnings(business_id: int = Path(ge=1), date_from: date | None = Query(default=None),
                date_to: date | None = Query(default=None), db: Session = Depends(get_db)):
    member_id = db.scalar(text("SELECT app.my_member_in(:b)"), {"b": business_id})
    if member_id is None:
        raise HTTPException(403, detail={"code": "forbidden", "message": "Bu amal uchun huquq yo'q"})
    if date_from is None or date_to is None:                       # standart: joriy oy (muassasa vaqti bo'yicha)
        today = db.scalar(text("SELECT (now() AT TIME ZONE timezone)::date FROM businesses WHERE id = :b"),
                          {"b": business_id})
        date_from, date_to = today.replace(day=1), today
    f, t = _period(date_from, date_to)
    rows = staff_rows(db, _params(business_id, f, t), member_id)
    r = rows[0] if rows else None
    return MyEarningsOut(date_from=f, date_to=t, completed=r.completed if r else 0,
                         awaiting_payment=r.awaiting_payment if r else 0, services=r.services if r else 0,
                         gross=r.gross if r else 0, discount=r.discount if r else 0, revenue=r.revenue if r else 0,
                         commission_percent=r.commission_percent if r else None,
                         commission=r.commission if r else None)
