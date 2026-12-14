"""Kassa va hisobotdagi sodda hisob: kelgan har mijoz — narxi, chegirmasi, bonusi, olingani va qarzi (sql/092).

"Kelgan" — xizmat boshlangan yoki yakunlangan, yoki "Mijoz keldi" belgisi bor bron. Bekor qilingan va kelmaganlar kirmaydi.
Bu yerdagi "olindi" — shu tashrif uchun to'langan pul (qaysi kuni to'langanidan qat'i nazar); kassaga tushgan pul esa
to'lov kuni bo'yicha alohida hisoblanadi. Ko'rinadigan qatorlarni RLS cheklaydi.
"""
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.schemas.finance import LedgerTotals, LedgerVisit

_CAME = "(a.status IN ('in_progress', 'completed') OR (a.status IN ('pending', 'confirmed') AND a.checked_in_at IS NOT NULL))"
_VISITS = f"""
    FROM appointments a
    CROSS JOIN (SELECT timezone FROM businesses WHERE id = :b) z(timezone)
    CROSS JOIN LATERAL (SELECT coalesce(sum(p.amount), 0)::bigint AS paid FROM payments p
                         WHERE p.appointment_id = a.id AND p.status = 'paid') pay
   WHERE a.business_id = :b AND {_CAME}
     AND a.starts_at >= CAST(:f AS timestamp) AT TIME ZONE z.timezone
     AND a.starts_at <  CAST(:t1 AS timestamp) AT TIME ZONE z.timezone
"""
_DUE = "greatest(a.total_price - a.discount - pay.paid, 0)"


def _params(business_id: int, f: date, t: date) -> dict:
    return {"b": business_id, "f": f, "t1": t + timedelta(days=1)}


def totals(db: Session, business_id: int, f: date, t: date) -> LedgerTotals:
    row = db.execute(text(f"""
        SELECT count(*) AS visits, count(*) FILTER (WHERE a.source = 'walk_in') AS walk_ins,
               coalesce(sum(a.total_price), 0)::bigint AS price,
               coalesce(sum(a.discount - a.bonus_amount), 0)::bigint AS discount,
               coalesce(sum(a.bonus_amount), 0)::bigint AS bonus,
               coalesce(sum(pay.paid), 0)::bigint AS paid,
               coalesce(sum({_DUE}), 0)::bigint AS due, count(*) FILTER (WHERE {_DUE} > 0) AS debtors
        {_VISITS}
    """), _params(business_id, f, t)).mappings().one()
    return LedgerTotals(**row)


def visits(db: Session, business_id: int, f: date, t: date) -> list[LedgerVisit]:
    rows = db.execute(text(f"""
        SELECT v.*, c.full_name AS client_name, coalesce(c.is_walk_in, FALSE) AS nameless, u.full_name AS member_name,
               coalesce(l.names, '{{}}') AS services, coalesce(l.names_ru, '{{}}') AS services_ru,
               coalesce((SELECT array_agg(DISTINCT p.method::text) FROM payments p
                          WHERE p.appointment_id = v.id AND p.status = 'paid'), '{{}}') AS methods
          FROM (SELECT a.id, a.starts_at, a.status::text AS status, a.source::text AS source, a.client_id, a.member_id,
                       a.total_price AS price, a.discount - a.bonus_amount AS discount, a.bonus_amount AS bonus,
                       pay.paid, {_DUE} AS due {_VISITS}) v
          LEFT JOIN business_clients c ON c.id = v.client_id
          LEFT JOIN business_members m ON m.id = v.member_id
          LEFT JOIN users u            ON u.id = m.user_id
          LEFT JOIN LATERAL (
                SELECT array_agg(s.service_name::text ORDER BY s.id) AS names,
                       array_agg(coalesce(nullif(btrim(sv.name_ru), ''), s.service_name)::text ORDER BY s.id) AS names_ru
                  FROM appointment_services s LEFT JOIN services sv ON sv.id = s.service_id
                 WHERE s.appointment_id = v.id) l ON TRUE
         ORDER BY v.starts_at DESC, v.id DESC
    """), _params(business_id, f, t)).mappings()
    return [LedgerVisit(**r) for r in rows]
