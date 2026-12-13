-- 088: yangi bron xabari mutaxassisga HAMDA mas'ullarga (TZ 2026-12-13). Muassasa turiga qaramaydi.
-- 078 da: faqat ilovadan tushgan bron, faqat mutaxassisga, mijoz telefonisiz va bir martalik urinish bilan.
-- Endi:
--   1) mijoz bron qilsa — mutaxassis + bronlarni boshqaradiganlar (direktor, menejer, qabulxona:
--      'appointments.manage' — 025/073 dagi ogohlantirishlar bilan bir xil qoida). Bir kishi ikki marta olmaydi;
--   2) bronni muassasaning o'zi qo'shsa (kalendar, tezkor bron) — faqat mutaxassisga, u o'zi qo'shmagan bo'lsa;
--   3) Telegram xabarida muassasa, xodim, mijoz ismi/telefoni, xizmat, sana va vaqt;
--   4) Telegram vaqtincha ishlamasa qayta uriniladi (087 dagi tg_retry_at). Ilova xabari bunga bog'liq emas.
-- Bekor qilish va ko'chirish xabarlari avvalgidek: mutaxassis va mijozga.

CREATE INDEX notifications_staff_tg_retry ON notifications (tg_retry_at)
    WHERE tg_retry_at IS NOT NULL AND type IN ('booking_new', 'booking_cancelled', 'booking_moved');

CREATE OR REPLACE FUNCTION app.notify_booking() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_type   TEXT;
    v_title  TEXT;
    v_when   TEXT;
    v_name   TEXT;
    v_user   BIGINT;
    v_owner  BIGINT;
    v_master TEXT;
    v_biz    TEXT;
    v_data   JSONB;
BEGIN
    v_data := jsonb_build_object('appointment_id', NEW.id);
    IF TG_OP = 'INSERT' THEN
        -- O'tib ketgan tashrif keyin kiritilsa — xabar kerak emas
        IF NEW.source IN ('admin', 'walk_in') AND NEW.ends_at <= now() THEN RETURN NEW; END IF;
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
    SELECT coalesce(nullif(btrim(c.full_name), ''), 'Mijoz'), c.user_id INTO v_name, v_user
      FROM business_clients c WHERE c.id = NEW.client_id;
    SELECT m.user_id, u.full_name INTO v_owner, v_master
      FROM business_members m JOIN users u ON u.id = m.user_id WHERE m.id = NEW.member_id;

    IF v_owner IS DISTINCT FROM app.uid() THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_owner, NEW.business_id, v_type, v_title, v_name || ', ' || v_when,
                v_data || jsonb_build_object('to', 'staff'));
    END IF;
    IF TG_OP = 'INSERT' AND NEW.source NOT IN ('admin', 'walk_in') THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        SELECT m.user_id, NEW.business_id, v_type, v_title, concat_ws(', ', v_name, v_when, v_master),
               v_data || jsonb_build_object('to', 'manager')
          FROM business_members m
         WHERE m.business_id = NEW.business_id AND m.is_active
           AND m.user_id <> v_owner AND m.user_id IS DISTINCT FROM app.uid()
           AND app.member_has_perm(m.id, 'appointments.manage');
    END IF;
    IF v_user IS NOT NULL AND v_user IS DISTINCT FROM app.uid() AND TG_OP = 'UPDATE' THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_user, NEW.business_id, v_type, v_title, v_biz || ', ' || v_when,
                jsonb_build_object('appointment_id', NEW.id));
    END IF;
    RETURN NEW;
END $$;

-- Navbatdagi bitta xabarni egallaydi (Telegram'dan OLDIN, alohida tranzaksiyada) va 2 daqiqalik "ijara" beradi:
-- worker natija yozmay to'xtasa xabar yo'qolmaydi. 1 soatdan eskisi yuborilmaydi.
-- chat_id NULL — yuborilmaydi: Telegram ulanmagan, xodim ishdan ketgan yoki yangi bron shu orada bekor bo'lgan.
-- Mijoz telefoni begona raqamli Telegram'ga ('mismatch', sql/082) berilmaydi.
DROP FUNCTION app.claim_staff_telegram();
CREATE FUNCTION app.claim_staff_telegram()
RETURNS TABLE (id BIGINT, chat_id BIGINT, type TEXT, title TEXT, body TEXT, business_name TEXT, staff_name TEXT,
               client_name TEXT, client_phone TEXT, services TEXT, slot_time TEXT, tries INTEGER)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT n.id FROM notifications n
         WHERE n.type IN ('booking_new', 'booking_cancelled', 'booking_moved')
           AND n.data ->> 'to' IN ('staff', 'manager') AND n.created_at > now() - interval '1 hour'
           AND (n.tg_sent_at IS NULL OR n.tg_retry_at <= now())
         ORDER BY n.created_at, n.id
         LIMIT 1
           FOR UPDATE SKIP LOCKED
    ), claimed AS (
        UPDATE notifications n
           SET tg_sent_at = now(), tg_retry_at = now() + interval '2 minutes',
               data = n.data || jsonb_build_object('tries', coalesce((n.data ->> 'tries')::int, 0) + 1)
          FROM due WHERE n.id = due.id
        RETURNING n.id, n.user_id, n.business_id, n.type, n.title, n.body, n.data
    )
    SELECT c.id,
           CASE WHEN c.type = 'booking_new' AND a.status = 'cancelled' THEN NULL ELSE t.chat_id END,
           c.type::text, c.title::text, c.body, b.name::text, mu.full_name::text,
           nullif(btrim(cl.full_name), '')::text,
           CASE WHEN t.tg_phone IS NULL OR t.tg_phone = t.phone THEN cl.phone::text END,
           (SELECT string_agg(s.service_name, ', ' ORDER BY s.id) FROM appointment_services s
             WHERE s.appointment_id = a.id),
           to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM.YYYY HH24:MI'),
           (c.data ->> 'tries')::int
      FROM claimed c
      JOIN businesses b             ON b.id = c.business_id
      LEFT JOIN appointments a      ON a.id = (c.data ->> 'appointment_id')::bigint
      LEFT JOIN business_clients cl ON cl.id = a.client_id
      LEFT JOIN business_members am ON am.id = a.member_id
      LEFT JOIN users mu            ON mu.id = am.user_id
      LEFT JOIN LATERAL (
          SELECT i.chat_id, i.tg_phone, u.phone
            FROM user_identities i JOIN users u ON u.id = i.user_id AND u.status = 'active'
           WHERE i.user_id = c.user_id AND i.provider = 'telegram' AND i.chat_id IS NOT NULL
             AND EXISTS (SELECT 1 FROM business_members m
                          WHERE m.business_id = c.business_id AND m.user_id = c.user_id AND m.is_active)
           ORDER BY i.id LIMIT 1
      ) t ON TRUE
$$;

-- Natija: sent | retry | blocked | failed | skipped. p_retry_after NULL — tugadi.
-- p_phone: mijoz raqami shu xodimga Telegram orqali berildi — auditga yoziladi (073 kabi).
CREATE FUNCTION app.staff_telegram_done(p_id BIGINT, p_status TEXT, p_retry_after INTEGER, p_phone BOOLEAN) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE notifications
       SET data = data || jsonb_build_object('telegram', p_status),
           tg_retry_at = now() + make_interval(secs => p_retry_after)
     WHERE id = p_id AND type IN ('booking_new', 'booking_cancelled', 'booking_moved');
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    SELECT n.business_id, n.user_id, 'telegram_phone', 'appointment', (n.data ->> 'appointment_id')::bigint,
           jsonb_build_object('reason', n.type)
      FROM notifications n
     WHERE n.id = p_id AND p_status = 'sent' AND p_phone
       AND n.type IN ('booking_new', 'booking_cancelled', 'booking_moved');
$$;

REVOKE ALL ON FUNCTION app.claim_staff_telegram(), app.staff_telegram_done(BIGINT, TEXT, INTEGER, BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.claim_staff_telegram(), app.staff_telegram_done(BIGINT, TEXT, INTEGER, BOOLEAN) TO app_worker;
