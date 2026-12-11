-- 080: "To'lov qabul qilindi" — ish yakunlangach to'lov tasdig'i (TZ 2026-12-11).
--
-- Qoida: bajarilgan (completed) bron hisobot, "Shu oy" va oylik hisobiga FAQAT to'lov tasdiqlangandan keyin tushadi.
-- Tasdiq — appointments.payment_confirmed_at. Uni faqat bazadagi funksiyalar qo'yadi/oladi:
--   * app.confirm_payment — "To'lov qabul qilindi" tugmasi: qolgan qarzni bitta to'lov sifatida yozadi va tasdiqlaydi;
--     takroriy bosish (ikki marta, ikki qurilmadan) — bron qatori qulflanadi, ikkinchisi hech narsa yozmaydi;
--   * kassada to'liq to'lov (app.accept_payment) yakunlangan bronni ham tasdiqlaydi — bu ham qo'lda "qabul qilish";
--   * to'lov qaytarilsa (refund) tasdiq olinadi — bron hisobotdan chiqadi, tugma qayta chiqadi.
-- Yakunlashning o'zi (status = completed) pulni hech qayerga yozmaydi.

ALTER TABLE appointments
    ADD COLUMN payment_confirmed_at TIMESTAMPTZ,
    ADD COLUMN payment_confirmed_by BIGINT REFERENCES business_members(id) ON DELETE SET NULL;

CREATE INDEX appointments_payment_confirmed_idx ON appointments (business_id, starts_at)
    WHERE status = 'completed' AND payment_confirmed_at IS NULL;

-- Bron uchun to'langan summa (RLS'siz: oddiy xodim payments jadvalini ko'rmaydi)
CREATE FUNCTION app._paid_sum(p_appointment BIGINT) RETURNS BIGINT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT coalesce(sum(amount), 0)::bigint FROM payments WHERE appointment_id = p_appointment AND status = 'paid'
$$;
REVOKE ALL ON FUNCTION app._paid_sum(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app._paid_sum(BIGINT) TO app_api, app_auth, app_worker;

-- 1) Ustunlarni API to'g'ridan-to'g'ri o'zgartira olmaydi (faqat quyidagi funksiyalar, ular bayroq qo'yadi).
-- 2) Bron yakunlanayotganda to'lov ALLAQACHON to'liq qabul qilingan bo'lsa (masalan, kassada oldindan) —
--    tasdiq avtomatik: pulni odam qo'lda qabul qilgan, qayta bosish shart emas.
CREATE FUNCTION app.guard_payment_confirmation() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF app.is_app_role()
       AND (NEW.payment_confirmed_at IS DISTINCT FROM OLD.payment_confirmed_at
            OR NEW.payment_confirmed_by IS DISTINCT FROM OLD.payment_confirmed_by)
       AND coalesce(current_setting('app.payment_confirm', true), '') <> '1' THEN
        RAISE EXCEPTION 'payment_confirmation_protected' USING ERRCODE = '42501';
    END IF;
    IF NEW.status = 'completed' AND OLD.status <> 'completed' AND NEW.payment_confirmed_at IS NULL
       AND app._paid_sum(NEW.id) >= NEW.total_price - NEW.discount THEN
        NEW.payment_confirmed_at := now();
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER appointments_payment_confirmation BEFORE UPDATE ON appointments
    FOR EACH ROW EXECUTE FUNCTION app.guard_payment_confirmation();

-- Mavjud ma'lumot: yakunlangan va to'liq to'langan bronlar — tasdiqlangan deb hisoblanadi (hisobot o'zgarmaydi)
UPDATE appointments a
   SET payment_confirmed_at = coalesce(p.last_paid, a.completed_at, a.ends_at)
  FROM (SELECT a2.id, max(p2.paid_at) FILTER (WHERE p2.status = 'paid') AS last_paid,
               coalesce(sum(p2.amount) FILTER (WHERE p2.status = 'paid'), 0) AS paid
          FROM appointments a2 LEFT JOIN payments p2 ON p2.appointment_id = a2.id
         WHERE a2.status = 'completed'
         GROUP BY a2.id) p
 WHERE p.id = a.id AND p.paid >= a.total_price - a.discount;


-- Ichki: bronni tasdiqlash (qulf chaqiruvchida). Qaytaradi: true — endi tasdiqlandi, false — allaqachon edi.
CREATE FUNCTION app._mark_payment_confirmed(p_appointment BIGINT, p_member BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_n INTEGER;
BEGIN
    PERFORM set_config('app.payment_confirm', '1', true);
    UPDATE appointments SET payment_confirmed_at = now(), payment_confirmed_by = p_member
     WHERE id = p_appointment AND payment_confirmed_at IS NULL;
    GET DIAGNOSTICS v_n = ROW_COUNT;
    PERFORM set_config('app.payment_confirm', '', true);
    RETURN v_n > 0;
END $$;
REVOKE ALL ON FUNCTION app._mark_payment_confirmed(BIGINT, BIGINT) FROM PUBLIC;


-- "To'lov qabul qilindi": qolgan qarz (bo'lsa) tanlangan usulda yoziladi va bron tasdiqlanadi.
-- Qaytaradi: yozilgan to'lov id (qarz 0 bo'lsa yoki allaqachon tasdiqlangan bo'lsa — NULL).
CREATE FUNCTION app.confirm_payment(p_business BIGINT, p_appointment BIGINT, p_method TEXT, p_note TEXT DEFAULT NULL)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    a      RECORD;
    v_paid BIGINT;
    v_due  BIGINT;
    v_id   BIGINT;
BEGIN
    IF p_method NOT IN ('cash', 'card', 'click', 'payme', 'uzum') THEN
        RAISE EXCEPTION 'invalid_method' USING ERRCODE = '23514';
    END IF;

    -- Qulf: bir vaqtdagi ikkinchi bosish birinchisi tugashini kutadi va tasdiqni ko'radi
    SELECT id, member_id, status, payment_confirmed_at, total_price - discount AS net INTO a
      FROM appointments WHERE id = p_appointment AND business_id = p_business FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    IF NOT app.can_accept_for(p_business, a.member_id) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF a.status IN ('cancelled', 'no_show') THEN
        RAISE EXCEPTION 'not_payable' USING ERRCODE = 'P0412';
    END IF;
    IF a.status <> 'completed' THEN
        RAISE EXCEPTION 'not_finished' USING ERRCODE = 'P0470';
    END IF;
    IF a.payment_confirmed_at IS NOT NULL THEN
        RETURN NULL;                                   -- takroriy bosish: hech narsa yozilmaydi
    END IF;

    SELECT coalesce(sum(amount), 0) INTO v_paid
      FROM payments WHERE appointment_id = p_appointment AND status = 'paid';
    v_due := a.net - v_paid;

    IF v_due > 0 THEN
        -- app.accept_payment to'liq summada bronni o'zi tasdiqlaydi (pastda)
        v_id := app.accept_payment(p_business, p_appointment, v_due, p_method, p_note);
    END IF;
    PERFORM app._mark_payment_confirmed(p_appointment, app.my_member_in(p_business));

    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_business, app.uid(), 'payment_confirmed', 'appointment', p_appointment,
            jsonb_build_object('amount', greatest(v_due, 0), 'method', p_method, 'already_paid', v_paid));
    RETURN v_id;
END $$;
REVOKE ALL ON FUNCTION app.confirm_payment(BIGINT, BIGINT, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.confirm_payment(BIGINT, BIGINT, TEXT, TEXT) TO app_api;


-- Kassa: yakunlangan bronga to'liq to'lov qabul qilinsa — tasdiq ham qo'yiladi. To'lov qaytarilsa — olinadi.
CREATE FUNCTION app.sync_payment_confirmation() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    a      RECORD;
    v_paid BIGINT;
BEGIN
    IF NEW.appointment_id IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT id, status, payment_confirmed_at, total_price - discount AS net INTO a
      FROM appointments WHERE id = NEW.appointment_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    IF TG_OP = 'UPDATE' AND NEW.status <> 'paid' AND OLD.status = 'paid' THEN
        IF a.payment_confirmed_at IS NOT NULL THEN
            PERFORM set_config('app.payment_confirm', '1', true);
            UPDATE appointments SET payment_confirmed_at = NULL, payment_confirmed_by = NULL WHERE id = a.id;
            PERFORM set_config('app.payment_confirm', '', true);
        END IF;
    ELSIF TG_OP = 'INSERT' AND NEW.status = 'paid' AND a.status = 'completed' AND a.payment_confirmed_at IS NULL THEN
        SELECT coalesce(sum(amount), 0) INTO v_paid
          FROM payments WHERE appointment_id = a.id AND status = 'paid';
        IF v_paid >= a.net THEN
            PERFORM app._mark_payment_confirmed(a.id, NEW.received_by);
        END IF;
    END IF;
    RETURN NULL;
END $$;

CREATE TRIGGER payments_confirmation AFTER INSERT OR UPDATE OF status ON payments
    FOR EACH ROW EXECUTE FUNCTION app.sync_payment_confirmation();


-- Oylik: komissiya tushumi faqat to'lovi tasdiqlangan bronlardan (hisobot va "Shu oy" bilan bir xil). 060 dagi funksiya,
-- yagona farq — WHERE da a.payment_confirmed_at IS NOT NULL. Huquqlar CREATE OR REPLACE da saqlanadi.
CREATE OR REPLACE FUNCTION app.generate_payroll(p_business BIGINT, p_start DATE, p_end DATE) RETURNS INTEGER
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_tz      TEXT;
    v_from    TIMESTAMPTZ;
    v_to      TIMESTAMPTZ;
    v_count   INTEGER := 0;
    m         RECORD;
    v_rev     BIGINT;
    v_clients INTEGER;
    v_comm    BIGINT;
    v_open    BIGINT;
    v_days    INTEGER;
    v_mins    INTEGER;
    v_late    INTEGER;
    v_absent  INTEGER;
    v_earned  BIGINT;
    v_pen     BIGINT;
    v_base    BIGINT;
BEGIN
    IF NOT app.has_perm(p_business, 'payroll.manage') THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF p_end < p_start OR p_end - p_start > 62 THEN
        RAISE EXCEPTION 'invalid_period' USING ERRCODE = '22023';
    END IF;

    SELECT timezone INTO v_tz FROM businesses WHERE id = p_business;
    v_from := p_start::timestamp AT TIME ZONE v_tz;
    v_to   := (p_end + 1)::timestamp AT TIME ZONE v_tz;

    FOR m IN
        SELECT c.member_id, c.base_salary, c.commission_percent, c.pay_type, c.daily_rate, c.hourly_rate,
               c.late_penalty, c.absence_penalty
          FROM member_compensation c
          JOIN business_members bm ON bm.id = c.member_id AND bm.is_active
         WHERE c.business_id = p_business
           AND (c.base_salary > 0 OR c.commission_percent > 0 OR c.daily_rate > 0 OR c.hourly_rate > 0)
    LOOP
        SELECT coalesce(sum(round(pay.paid * sh.share)), 0)::bigint, count(*)::int INTO v_rev, v_clients
          FROM appointments a
          JOIN LATERAL (SELECT sum(p.amount) AS paid FROM payments p
                         WHERE p.appointment_id = a.id AND p.status = 'paid'
                           AND p.paid_at >= v_from AND p.paid_at < v_to) pay ON pay.paid > 0
          JOIN LATERAL (
                SELECT CASE WHEN count(*) = 0 THEN (a.member_id = m.member_id)::int::numeric
                            WHEN sum(l.price) = 0 THEN 0::numeric
                            ELSE coalesce(sum(l.price) FILTER (
                                     WHERE NOT l.house AND coalesce(l.member_id, a.member_id) = m.member_id), 0)::numeric
                                 / sum(l.price) END AS share,
                       (count(*) = 0 AND a.member_id = m.member_id)
                       OR count(*) FILTER (WHERE NOT l.house AND coalesce(l.member_id, a.member_id) = m.member_id) > 0
                           AS mine
                  FROM appointment_services l WHERE l.appointment_id = a.id) sh ON sh.mine
         WHERE a.business_id = p_business AND a.payment_confirmed_at IS NOT NULL;   -- 080

        -- Tabel ko'rsatkichlari (kelajakdagi kunlar hisoblanmaydi)
        SELECT count(*) FILTER (WHERE t.status IN ('work', 'late'))::int,
               coalesce(sum(t.worked_min), 0)::int,
               count(*) FILTER (WHERE t.status = 'late')::int,
               count(*) FILTER (WHERE t.status = 'absent')::int
          INTO v_days, v_mins, v_late, v_absent
          FROM app.timesheet_days(p_business, p_start, p_end, m.member_id) t;

        v_earned := CASE m.pay_type
                        WHEN 'daily'  THEN v_days * m.daily_rate
                        WHEN 'hourly' THEN round(v_mins * m.hourly_rate / 60.0)::bigint
                        ELSE m.base_salary END;
        v_pen  := least(v_earned, v_late * m.late_penalty + v_absent * m.absence_penalty);
        v_base := v_earned - v_pen;
        v_comm := round(v_rev * m.commission_percent / 100);
        v_open := app.open_advances(m.member_id, p_end);

        INSERT INTO payrolls (business_id, member_id, period_start, period_end, base_salary, commission,
                              revenue, commission_percent, clients, advances,
                              pay_type, worked_days, worked_minutes, late_count, absent_days, penalties)
        VALUES (p_business, m.member_id, p_start, p_end, v_base, v_comm, v_rev, m.commission_percent,
                v_clients, least(v_open, v_base + v_comm),
                m.pay_type, v_days, v_mins, v_late, v_absent, v_pen)
        ON CONFLICT (member_id, period_start, period_end) DO UPDATE
           SET base_salary = EXCLUDED.base_salary, commission = EXCLUDED.commission,
               revenue = EXCLUDED.revenue, commission_percent = EXCLUDED.commission_percent,
               clients = EXCLUDED.clients, pay_type = EXCLUDED.pay_type, worked_days = EXCLUDED.worked_days,
               worked_minutes = EXCLUDED.worked_minutes, late_count = EXCLUDED.late_count,
               absent_days = EXCLUDED.absent_days, penalties = EXCLUDED.penalties,
               advances = greatest(0, least(v_open, EXCLUDED.base_salary + EXCLUDED.commission
                                                    + payrolls.bonus - payrolls.deductions))
         WHERE payrolls.status = 'draft';
        v_count := v_count + 1;
    END LOOP;

    INSERT INTO audit_logs (business_id, user_id, action, entity_type, changes)
    VALUES (p_business, app.uid(), 'generate', 'payroll',
            jsonb_build_object('from', p_start, 'to', p_end, 'members', v_count));
    RETURN v_count;
END $$;
