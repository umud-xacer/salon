-- 090: mijoz "Keldim" bosganda xodim va mas'ullarga Telegram ham (TZ 2026-12-13). Muassasa turiga qaramaydi.
-- 074 dan beri: 'client_arrived' ilova/panel xabari va push — mutaxassis + 'appointments.manage' egalariga, bir marta.
-- Endi shu yozuvlar 088 dagi Telegram navbatiga ham kiradi: egallash, qayta urinish, bloklangan bot, raqam himoyasi umumiy.
-- app.client_arrived o'zgarmadi — "Keldim" Telegram'ga bog'liq emas.

-- Deploydan oldin yuborilgan eski xabarlar Telegram'ga chiqib ketmasin
UPDATE notifications SET tg_sent_at = created_at WHERE type = 'client_arrived' AND tg_sent_at IS NULL;

DROP INDEX notifications_staff_tg;
CREATE INDEX notifications_staff_tg ON notifications (created_at)
    WHERE tg_sent_at IS NULL AND type IN ('booking_new', 'booking_cancelled', 'booking_moved', 'client_arrived');
DROP INDEX notifications_staff_tg_retry;
CREATE INDEX notifications_staff_tg_retry ON notifications (tg_retry_at)
    WHERE tg_retry_at IS NOT NULL AND type IN ('booking_new', 'booking_cancelled', 'booking_moved', 'client_arrived');

-- 088 dagi ta'rif; farqi — 'client_arrived': sarlavhada kelgan vaqti, kartada ism bo'lmasa ilova profilidagi ism.
-- Yuborilguncha belgi olib tashlangan yoki bron bekor bo'lgan bo'lsa, yoki xodim mijozning o'zi bo'lsa — yuborilmaydi.
CREATE OR REPLACE FUNCTION app.claim_staff_telegram()
RETURNS TABLE (id BIGINT, chat_id BIGINT, type TEXT, title TEXT, body TEXT, business_name TEXT, staff_name TEXT,
               client_name TEXT, client_phone TEXT, services TEXT, slot_time TEXT, tries INTEGER)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT n.id FROM notifications n
         WHERE n.type IN ('booking_new', 'booking_cancelled', 'booking_moved', 'client_arrived')
           AND (n.type = 'client_arrived' OR n.data ->> 'to' IN ('staff', 'manager')) AND n.created_at > now() - interval '1 hour'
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
           CASE WHEN c.type = 'booking_new' AND a.status = 'cancelled' THEN NULL
                WHEN c.type = 'client_arrived'
                     AND (a.checked_in_at IS NULL OR a.status IN ('cancelled', 'no_show') OR cl.user_id = c.user_id) THEN NULL
                ELSE t.chat_id END,
           c.type::text,
           (CASE WHEN c.type = 'client_arrived'
                 THEN c.title || coalesce(' — ' || to_char(a.checked_in_at AT TIME ZONE b.timezone, 'HH24:MI'), '')
                 ELSE c.title END)::text, c.body, b.name::text, mu.full_name::text,
           coalesce(nullif(btrim(cl.full_name), ''), nullif(btrim(c.data ->> 'client_name'), ''))::text,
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

-- 088 dagi ta'rif; farqi faqat xabar turlari ro'yxatida
CREATE OR REPLACE FUNCTION app.staff_telegram_done(p_id BIGINT, p_status TEXT, p_retry_after INTEGER, p_phone BOOLEAN) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE notifications
       SET data = data || jsonb_build_object('telegram', p_status),
           tg_retry_at = now() + make_interval(secs => p_retry_after)
     WHERE id = p_id AND type IN ('booking_new', 'booking_cancelled', 'booking_moved', 'client_arrived');
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    SELECT n.business_id, n.user_id, 'telegram_phone', 'appointment', (n.data ->> 'appointment_id')::bigint,
           jsonb_build_object('reason', n.type)
      FROM notifications n
     WHERE n.id = p_id AND p_status = 'sent' AND p_phone
       AND n.type IN ('booking_new', 'booking_cancelled', 'booking_moved', 'client_arrived');
$$;
