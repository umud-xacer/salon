-- ════════════════════════════════════════════════════════════════════════════
--  Bronni ikki bosqichli tasdiqlash va 30 daqiqalik kuzatuv (TZ 2026-12-08)
--
--  1) Mijoz ilovadan bron qiladi ('pending') -> tanlangan mutaxassisga "Yangi bron — tasdiqlaysizmi?"
--  2) Mutaxassis (yoki qabulxona) tasdiqlaydi: 'pending' -> 'confirmed'
--  3) Mijozga "Bron tasdiqlandi. Borasizmi?" xabari (push'da "Boraman / Bormayman" tugmalari)
--  4) Mijoz shu xabardan keyin N daqiqa (standart 30) ichida "Boraman" demasa — mutaxassisga SMS
--     "Mijoz tasdiqlamadi, telefon qilib bog'laning" va ilovada/panelda ogohlantirish
--     (mutaxassis + bronlarni boshqaradiganlar). Bitta bron uchun bir marta.
--  Yo'nalishga bog'liq emas: barcha muassasa turlari (sartarosh, stomatolog, LOR, kosmetolog, SPA ...) uchun
--  bir xil ishlaydi — mantiq faqat bron holatiga qaraydi.
--  Mijoz tasdiqlasa, bron bekor qilinsa, vaqti o'zgarsa yoki boshlanib qolsa — SMS ketmaydi.
-- ════════════════════════════════════════════════════════════════════════════

CREATE TABLE appointment_confirm_followups (
    appointment_id BIGINT PRIMARY KEY REFERENCES appointments(id) ON DELETE CASCADE,
    business_id    BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    starts_at      TIMESTAMPTZ NOT NULL,                  -- tasdiqlangan vaqt: keyin o'zgarsa SMS ketmaydi
    notified_at    TIMESTAMPTZ NOT NULL DEFAULT now(),    -- mijozga "Bron tasdiqlandi" xabari
    alerted_at     TIMESTAMPTZ,                           -- kuzatuv yopildi (ogohlantirish ketdi yoki kerak bo'lmadi)
    outcome        TEXT CHECK (outcome IN ('pending_sms', 'sms_sent', 'sms_failed', 'sms_disabled', 'no_phone', 'skipped'))
);
CREATE INDEX ON appointment_confirm_followups (notified_at) WHERE alerted_at IS NULL;

ALTER TABLE appointment_confirm_followups ENABLE ROW LEVEL SECURITY;
CREATE POLICY superadmin_all ON appointment_confirm_followups TO app_api
    USING (app.is_superadmin()) WITH CHECK (app.is_superadmin());
-- Bronni ko'ra olgan kishi holatini ko'radi; yozish faqat quyidagi funksiyalar orqali
CREATE POLICY read ON appointment_confirm_followups FOR SELECT TO app_api
    USING (EXISTS (SELECT 1 FROM appointments a WHERE a.id = appointment_id));
GRANT SELECT ON appointment_confirm_followups TO app_api;


-- ─── 1-bosqich: mutaxassisga "tasdiqlaysizmi?" ──────────────────────────────
-- 007_push.sql dagi trigger; faqat yangi bron xabarining matni va 'confirm_booking' amali qo'shildi
CREATE OR REPLACE FUNCTION app.notify_booking() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_type  TEXT;
    v_title TEXT;
    v_when  TEXT;
    v_name  TEXT;
    v_user  BIGINT;
    v_owner BIGINT;
    v_biz   TEXT;
    v_data  JSONB;
BEGIN
    v_data := jsonb_build_object('appointment_id', NEW.id);
    IF TG_OP = 'INSERT' THEN
        IF NEW.source <> 'app' THEN RETURN NEW; END IF;
        v_type := 'booking_new';
        IF NEW.status = 'pending' THEN
            v_title := 'Yangi bron — tasdiqlaysizmi?';
            v_data := v_data || jsonb_build_object('action', 'confirm_booking');
        ELSE
            v_title := 'Yangi bron';
        END IF;
    ELSIF NEW.status = 'cancelled' AND OLD.status <> 'cancelled' THEN
        v_type := 'booking_cancelled'; v_title := 'Bron bekor qilindi';
    ELSIF NEW.starts_at <> OLD.starts_at THEN
        v_type := 'booking_moved'; v_title := 'Bron vaqti o''zgardi';
    ELSE
        RETURN NEW;
    END IF;

    SELECT to_char(NEW.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI'), b.name INTO v_when, v_biz
      FROM businesses b WHERE b.id = NEW.business_id;
    SELECT c.full_name, c.user_id INTO v_name, v_user FROM business_clients c WHERE c.id = NEW.client_id;
    SELECT m.user_id INTO v_owner FROM business_members m WHERE m.id = NEW.member_id;

    IF v_owner IS DISTINCT FROM app.uid() THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_owner, NEW.business_id, v_type, v_title, v_name || ', ' || v_when, v_data);
    END IF;
    IF v_user IS NOT NULL AND v_user IS DISTINCT FROM app.uid() AND TG_OP = 'UPDATE' THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_user, NEW.business_id, v_type, v_title, v_biz || ', ' || v_when,
                jsonb_build_object('appointment_id', NEW.id));
    END IF;
    RETURN NEW;
END $$;


-- ─── 2-bosqich: mutaxassis O'Z bronini tasdiqlay oladi ──────────────────────────
-- 002_security.sql dagi himoya: oddiy xodim faqat holatni o'zgartiradi (narx, vaqt, mijoz — yo'q). Endi TZ bo'yicha
-- 'pending' -> 'confirmed' ham mumkin, lekin faqat o'ziga yozilgan bronda (boshqa ustanikiga RLS ham yo'l bermaydi).
CREATE OR REPLACE FUNCTION app.guard_appointments() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF NOT app.is_app_role() THEN RETURN NEW; END IF;
    IF NEW.business_id <> OLD.business_id THEN
        RAISE EXCEPTION 'business_id_immutable' USING ERRCODE = '42501';
    END IF;
    IF NOT app.has_perm(NEW.business_id, 'appointments.manage') THEN
        IF   NEW.client_id   IS DISTINCT FROM OLD.client_id
          OR NEW.member_id   IS DISTINCT FROM OLD.member_id
          OR NEW.starts_at   IS DISTINCT FROM OLD.starts_at
          OR NEW.ends_at     IS DISTINCT FROM OLD.ends_at
          OR NEW.total_price IS DISTINCT FROM OLD.total_price
          OR NEW.discount    IS DISTINCT FROM OLD.discount
          OR NEW.source      IS DISTINCT FROM OLD.source
          OR NEW.created_by  IS DISTINCT FROM OLD.created_by THEN
            RAISE EXCEPTION 'staff_can_change_status_only' USING ERRCODE = '42501';
        END IF;
        IF NEW.status <> OLD.status
           AND NOT (NEW.status IN ('in_progress', 'completed', 'no_show')
                    OR (OLD.status = 'pending' AND NEW.status = 'confirmed'
                        AND NEW.member_id = ANY (app.my_member_ids()))) THEN
            RAISE EXCEPTION 'status_not_allowed' USING ERRCODE = '42501';
        END IF;
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END $$;


-- ─── 3-bosqich: tasdiqlangach mijozga xabar va kuzatuv boshlanadi ─────────────
CREATE FUNCTION app.start_confirm_followup() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_user BIGINT;
BEGIN
    IF NEW.starts_at <= now() THEN RETURN NEW; END IF;
    SELECT c.user_id INTO v_user FROM business_clients c WHERE c.id = NEW.client_id;
    IF v_user IS NULL THEN RETURN NEW; END IF;          -- ilovasiz mijoz "Boraman" bosa olmaydi
    IF EXISTS (SELECT 1 FROM appointment_reminders r
                WHERE r.appointment_id = NEW.id AND r.confirmed_at IS NOT NULL) THEN
        RETURN NEW;                                      -- mijoz allaqachon "Boraman" degan
    END IF;

    INSERT INTO appointment_confirm_followups (appointment_id, business_id, starts_at)
    VALUES (NEW.id, NEW.business_id, NEW.starts_at)
    ON CONFLICT (appointment_id) DO NOTHING;             -- bitta bron — bitta kuzatuv
    IF NOT FOUND THEN RETURN NEW; END IF;

    INSERT INTO notifications (user_id, business_id, type, title, body, data)
    SELECT v_user, NEW.business_id, 'booking_confirmed', 'Bron tasdiqlandi',
           b.name || ', ' || to_char(NEW.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI')
               || '. Borasizmi? «Boraman» tugmasini bosing',
           jsonb_build_object('appointment_id', NEW.id, 'action', 'confirm_attendance')
      FROM businesses b WHERE b.id = NEW.business_id;
    RETURN NEW;
END $$;
CREATE TRIGGER start_confirm_followup AFTER UPDATE OF status ON appointments FOR EACH ROW
    WHEN (OLD.status = 'pending' AND NEW.status = 'confirmed') EXECUTE FUNCTION app.start_confirm_followup();


-- ─── 4-bosqich: fon jarayoni (app_worker) ───────────────────────────────────
-- Endi kerak bo'lmagan kuzatuvlar yopiladi: SMS ketmaydi
CREATE FUNCTION app.close_stale_followups() RETURNS INTEGER
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH closed AS (
        UPDATE appointment_confirm_followups f SET alerted_at = now(), outcome = 'skipped'
          FROM appointments a
         WHERE a.id = f.appointment_id AND f.alerted_at IS NULL
           AND (a.status <> 'confirmed' OR a.starts_at <> f.starts_at OR a.starts_at <= now()
                OR EXISTS (SELECT 1 FROM appointment_reminders r
                            WHERE r.appointment_id = a.id AND r.confirmed_at IS NOT NULL))
        RETURNING 1
    )
    SELECT count(*)::int FROM closed
$$;

-- Muddati o'tgan bitta kuzatuvni "egallaydi" (SMS dan OLDIN, alohida tranzaksiyada): worker SMS yuborib
-- yiqilsa ham qayta yubormaydi — bitta bron uchun ko'pi bilan bitta SMS. Ilovadagi ogohlantirish shu yerda yoziladi.
CREATE FUNCTION app.claim_unconfirmed(p_wait_min INTEGER)
RETURNS TABLE (appointment_id BIGINT, master_phone TEXT, client_name TEXT, client_phone TEXT, slot_time TEXT,
               business_name TEXT)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT f.appointment_id
          FROM appointment_confirm_followups f
          JOIN appointments a ON a.id = f.appointment_id
         WHERE f.alerted_at IS NULL
           AND f.notified_at + make_interval(mins => p_wait_min) <= now()
           AND a.status = 'confirmed' AND a.starts_at = f.starts_at AND a.starts_at > now()
           AND NOT EXISTS (SELECT 1 FROM appointment_reminders r
                            WHERE r.appointment_id = a.id AND r.confirmed_at IS NOT NULL)
         ORDER BY f.notified_at
         LIMIT 1
           FOR UPDATE OF f SKIP LOCKED
    ), claimed AS (
        UPDATE appointment_confirm_followups f SET alerted_at = now(), outcome = 'pending_sms'
          FROM due WHERE f.appointment_id = due.appointment_id
        RETURNING f.appointment_id
    ), targets AS (
        -- Mutaxassis o'zi + bronlarni boshqaradiganlar (qabulxona, direktor); bir kishi ikki marta olmaydi
        SELECT DISTINCT c.appointment_id, m.user_id
          FROM claimed c
          JOIN appointments a     ON a.id = c.appointment_id
          JOIN business_members m ON m.business_id = a.business_id AND m.is_active
         WHERE m.id = a.member_id OR app.member_has_perm(m.id, 'appointments.manage')
    ), notified AS (
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        SELECT t.user_id, a.business_id, 'attendance_alert', 'Mijoz tasdiqlamadi',
               coalesce(nullif(btrim(cl.full_name), ''), 'Mijoz') || ', '
                   || to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI')
                   || ': mijoz bron tasdiqlanganidan keyin ' || p_wait_min
                   || ' daqiqa ichida javob bermadi. Telefon qilib bog''laning',
               jsonb_build_object('appointment_id', a.id, 'action', 'call_client', 'client_name', cl.full_name,
                                  'starts_at', a.starts_at, 'master', mu.full_name, 'reason', 'not_confirmed')
          FROM targets t
          JOIN appointments a      ON a.id = t.appointment_id
          JOIN business_clients cl ON cl.id = a.client_id
          JOIN businesses b        ON b.id = a.business_id
          JOIN business_members am ON am.id = a.member_id
          JOIN users mu            ON mu.id = am.user_id
        RETURNING 1
    )
    SELECT c.appointment_id,
           CASE WHEN mu.status = 'active' THEN mu.phone::text END,
           nullif(btrim(cl.full_name), '')::text, cl.phone::text,
           to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI'), b.name::text
      FROM claimed c
      JOIN appointments a      ON a.id = c.appointment_id
      JOIN business_clients cl ON cl.id = a.client_id
      JOIN businesses b        ON b.id = a.business_id
      JOIN business_members am ON am.id = a.member_id
      JOIN users mu            ON mu.id = am.user_id
$$;                                                      -- 'notified' CTE o'qilmasa ham bajariladi (PostgreSQL)

-- SMS natijasi. Raqam SMS orqali mutaxassisga berilgani auditga yoziladi (app.client_contact kabi)
CREATE FUNCTION app.finish_unconfirmed(p_id BIGINT, p_outcome TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE appointment_confirm_followups SET outcome = p_outcome
     WHERE appointment_id = p_id AND outcome = 'pending_sms';
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    SELECT a.business_id, m.user_id, 'sms_phone', 'appointment', a.id, jsonb_build_object('reason', 'not_confirmed')
      FROM appointments a JOIN business_members m ON m.id = a.member_id
     WHERE a.id = p_id AND p_outcome = 'sms_sent';
$$;


-- ─── "Boraman" va qo'ng'iroq tugmasi yangi ogohlantirishni ham hisobga oladi ─────
CREATE OR REPLACE FUNCTION app.mark_attending(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_was_alerted BOOLEAN;
BEGIN
    SELECT coalesce((SELECT r.alerted_at IS NOT NULL AND r.confirmed_at IS NULL
                       FROM appointment_reminders r WHERE r.appointment_id = p_id), false)
        OR EXISTS (SELECT 1 FROM appointment_confirm_followups f
                    WHERE f.appointment_id = p_id AND f.alerted_at IS NOT NULL AND f.outcome <> 'skipped')
      INTO v_was_alerted;
    -- "Boraman" oldin bosilgan bo'lsa, qayta xabar kerak emas
    IF EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = p_id AND r.confirmed_at IS NOT NULL) THEN
        v_was_alerted := false;
    END IF;

    INSERT INTO appointment_reminders (appointment_id, business_id, confirmed_at)
    SELECT a.id, a.business_id, now() FROM appointments a WHERE a.id = p_id
    ON CONFLICT (appointment_id) DO UPDATE
        SET confirmed_at = coalesce(appointment_reminders.confirmed_at, EXCLUDED.confirmed_at);

    IF v_was_alerted THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        SELECT m.user_id, a.business_id, 'attendance_confirmed', 'Mijoz tasdiqladi',
               c.full_name || ' keladi, qo''ng''iroq kerak emas', jsonb_build_object('appointment_id', a.id)
          FROM appointments a
          JOIN business_members m ON m.id = a.member_id
          JOIN business_clients c ON c.id = a.client_id
         WHERE a.id = p_id;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION app.client_contact(p_id BIGINT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v       appointments%ROWTYPE;
    v_phone TEXT;
BEGIN
    SELECT * INTO v FROM appointments WHERE id = p_id;
    IF NOT FOUND OR NOT (v.member_id = ANY (app.my_member_ids()) OR app.has_perm(v.business_id, 'appointments.manage')) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF v.status NOT IN ('pending', 'confirmed') OR v.ends_at <= now()
       OR EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = p_id AND r.confirmed_at IS NOT NULL)
       OR NOT (EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = p_id AND r.alerted_at IS NOT NULL)
               OR EXISTS (SELECT 1 FROM appointment_confirm_followups f
                           WHERE f.appointment_id = p_id AND f.alerted_at IS NOT NULL AND f.outcome <> 'skipped'))
    THEN
        RAISE EXCEPTION 'no_open_alert' USING ERRCODE = '42501';
    END IF;

    SELECT phone INTO v_phone FROM business_clients WHERE id = v.client_id;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id)
    VALUES (v.business_id, app.uid(), 'view_phone', 'appointment', p_id);
    RETURN v_phone;
END $$;


REVOKE ALL ON FUNCTION app.start_confirm_followup(), app.close_stale_followups(), app.claim_unconfirmed(INTEGER),
                       app.finish_unconfirmed(BIGINT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.close_stale_followups(), app.claim_unconfirmed(INTEGER),
                          app.finish_unconfirmed(BIGINT, TEXT) TO app_worker;
