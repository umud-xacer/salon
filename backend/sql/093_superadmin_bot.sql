-- Super Admin uchun alohida Telegram bot (2026-12-15).
--
-- Kirish: bot odamning O'Z kontaktini oladi (Telegram tasdiqlagan raqam). Raqam asosiy Super Admin raqami yoki serverdagi
-- SUPERADMIN_2FA_PHONES ro'yxatida bo'lsa — bog'lanadi. Har amalda qayta tekshiriladi: raqam ro'yxatdan olinsa yoki
-- Super Admin hisobi yopilsa, bot o'sha zahoti yopiladi. Bot amallari asosiy Super Admin nomidan bajariladi, audit
-- jurnalida qaysi raqamdan bosilgani qoladi.
-- Xabarlar: yangi ariza va yangi lokatsiya hamma bog'langan raqamga boradi; saytda yoki boshqa telefonda ko'rib
-- chiqilsa, botdagi xabar natija bilan yangilanadi.
-- p_extra — SUPERADMIN_2FA_PHONES (sozlama serverda, bazada emas).

CREATE TABLE superadmin_bot_admins (
    tg_user_id BIGINT PRIMARY KEY,
    chat_id    BIGINT NOT NULL,
    phone      VARCHAR(16) NOT NULL UNIQUE,              -- bitta raqam — bitta Telegram
    name       VARCHAR(120),
    state      JSONB,                                    -- kutilayotgan matn: rad etish sababi yoki qidiruv
    linked_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE superadmin_bot_notices (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind       VARCHAR(10) NOT NULL CHECK (kind IN ('signup', 'location')),
    ref_id     BIGINT NOT NULL,                          -- business_signups.business_id yoki business_location_requests.id
    business_id BIGINT NOT NULL,
    tg_user_id BIGINT NOT NULL REFERENCES superadmin_bot_admins(tg_user_id) ON DELETE CASCADE,
    message_id BIGINT,
    body       TEXT,                                     -- yakunda natija qo'shib tahrirlash uchun, keyin o'chadi
    tries      INTEGER NOT NULL DEFAULT 1,
    next_at    TIMESTAMPTZ NOT NULL,
    sent_at    TIMESTAMPTZ,
    closed_at  TIMESTAMPTZ,
    UNIQUE (kind, ref_id, tg_user_id)
);
CREATE INDEX ON superadmin_bot_notices (id) WHERE closed_at IS NULL AND sent_at IS NOT NULL;
-- Hech qaysi rolga to'g'ridan-to'g'ri huquq yo'q: faqat quyidagi funksiyalar
ALTER TABLE superadmin_bot_admins ENABLE ROW LEVEL SECURITY;
ALTER TABLE superadmin_bot_notices ENABLE ROW LEVEL SECURITY;

-- Raqamga ruxsat bormi: bo'lsa — nomidan ishlanadigan Super Admin hisobi
CREATE FUNCTION app.superadmin_bot_owner(p_phone TEXT, p_extra TEXT[]) RETURNS BIGINT
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT u.id FROM users u
     WHERE u.is_superadmin AND u.status = 'active' AND (u.phone = p_phone OR p_phone = ANY (p_extra))
       AND NOT EXISTS (SELECT 1 FROM users x WHERE x.phone = p_phone AND x.status = 'blocked')
     ORDER BY (u.phone = p_phone) DESC, u.id LIMIT 1
$$;

CREATE FUNCTION app.superadmin_bot_link(p_tg BIGINT, p_chat BIGINT, p_phone TEXT, p_name TEXT, p_extra TEXT[]) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_uid BIGINT := app.superadmin_bot_owner(p_phone, p_extra);
BEGIN
    IF v_uid IS NULL THEN
        RETURN NULL;
    END IF;
    DELETE FROM superadmin_bot_admins WHERE phone = p_phone AND tg_user_id <> p_tg;
    INSERT INTO superadmin_bot_admins (tg_user_id, chat_id, phone, name) VALUES (p_tg, p_chat, p_phone, left(p_name, 120))
    ON CONFLICT (tg_user_id) DO UPDATE SET chat_id = EXCLUDED.chat_id, phone = EXCLUDED.phone, name = EXCLUDED.name,
                                           state = NULL, linked_at = now();
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, v_uid, 'link', 'superadmin_bot', NULL, jsonb_build_object('phone', p_phone));
    RETURN v_uid;
END $$;

CREATE FUNCTION app.superadmin_bot_session(p_tg BIGINT, p_extra TEXT[])
RETURNS TABLE (user_id BIGINT, phone TEXT, state JSONB)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT app.superadmin_bot_owner(a.phone, p_extra), a.phone::text, a.state
      FROM superadmin_bot_admins a
     WHERE a.tg_user_id = p_tg AND app.superadmin_bot_owner(a.phone, p_extra) IS NOT NULL
$$;

CREATE FUNCTION app.superadmin_bot_state(p_tg BIGINT, p_state JSONB) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE superadmin_bot_admins SET state = p_state WHERE tg_user_id = p_tg
$$;

CREATE FUNCTION app.superadmin_bot_list(p_extra TEXT[])
RETURNS TABLE (tg_user_id BIGINT, chat_id BIGINT, phone TEXT, name TEXT, linked_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT a.tg_user_id, a.chat_id, a.phone::text, a.name::text, a.linked_at FROM superadmin_bot_admins a
     WHERE app.superadmin_bot_owner(a.phone, p_extra) IS NOT NULL ORDER BY a.linked_at
$$;

CREATE FUNCTION app.superadmin_bot_unlink(p_tg BIGINT, p_by BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_phone TEXT;
BEGIN
    DELETE FROM superadmin_bot_admins WHERE tg_user_id = p_tg RETURNING phone INTO v_phone;
    IF v_phone IS NULL THEN
        RETURN FALSE;
    END IF;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, p_by, 'unlink', 'superadmin_bot', NULL, jsonb_build_object('phone', v_phone));
    RETURN TRUE;
END $$;

-- ─── Worker ─────────────────────────────────────────────────────────────────────────────────────
-- Yuboriladigan xabarlar. Qator yuborishdan OLDIN band qilinadi; yuborilmasa 1, 2, 4 ... daqiqadan keyin qayta (8 marta).
-- Arizasi hali tasdiqlanmagan muassasaning lokatsiyasi alohida xabar qilinmaydi — avval ariza ko'riladi.
CREATE FUNCTION app.superadmin_bot_due(p_extra TEXT[])
RETURNS TABLE (id BIGINT, kind TEXT, ref_id BIGINT, chat_id BIGINT, data JSONB)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH admins AS MATERIALIZED (
        SELECT a.tg_user_id, a.chat_id FROM superadmin_bot_admins a WHERE app.superadmin_bot_owner(a.phone, p_extra) IS NOT NULL
    ), items AS (
        SELECT 'signup'::text AS kind, s.business_id AS ref_id, s.business_id, s.created_at AS at
          FROM business_signups s WHERE s.status = 'pending'
        UNION ALL
        SELECT 'location', q.id, q.business_id, q.submitted_at FROM business_location_requests q
         WHERE q.status = 'pending'
           AND NOT EXISTS (SELECT 1 FROM business_signups s WHERE s.business_id = q.business_id AND s.status = 'pending')
    ), claimed AS (
        INSERT INTO superadmin_bot_notices AS n (kind, ref_id, business_id, tg_user_id, next_at)
        SELECT i.kind, i.ref_id, i.business_id, a.tg_user_id, now() + interval '1 minute'
          FROM items i CROSS JOIN admins a ORDER BY i.at
        ON CONFLICT (kind, ref_id, tg_user_id) DO UPDATE
           SET tries = n.tries + 1, next_at = now() + interval '1 minute' * (2 ^ n.tries)
         WHERE n.sent_at IS NULL AND n.next_at <= now() AND n.tries < 8
        RETURNING n.id, n.kind::text AS kind, n.ref_id, n.business_id, n.tg_user_id
    )
    SELECT c.id, c.kind, c.ref_id, a.chat_id, jsonb_build_object(
               'name', b.name || coalesce(' · ' || b.branch_name, ''), 'type', cat.name_uz,
               'region', coalesce(q.region, b.region), 'city', coalesce(q.city, b.city),
               'address', coalesce(q.address, b.address), 'has_point', coalesce(q.location, b.location) IS NOT NULL,
               'moved_m', round(ST_Distance(q.location, b.location))::int,
               'team_size', s.team_size, 'contact_phone', s.contact_phone, 'owner_name', u.full_name, 'owner_phone', u.phone,
               'at', coalesce(CASE WHEN c.kind = 'location' THEN q.submitted_at END, s.created_at))
      FROM claimed c
      JOIN admins a ON a.tg_user_id = c.tg_user_id
      JOIN businesses b ON b.id = c.business_id
      JOIN business_categories cat ON cat.id = b.category_id
      LEFT JOIN business_signups s ON s.business_id = b.id
      LEFT JOIN business_location_requests q ON q.business_id = b.id AND q.status = 'pending'
      LEFT JOIN LATERAL (SELECT m.user_id FROM business_members m WHERE m.business_id = b.id AND m.role = 'owner' AND m.is_active
                          ORDER BY m.id LIMIT 1) o ON TRUE
      LEFT JOIN users u ON u.id = coalesce(s.owner_user_id, o.user_id)
     ORDER BY c.id
$$;

-- p_message NULL — bot bloklangan: shu raqamga bu xabar qayta urinilmaydi
CREATE FUNCTION app.superadmin_bot_sent(p_id BIGINT, p_message BIGINT, p_body TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE superadmin_bot_notices
       SET message_id = p_message, body = p_body, sent_at = CASE WHEN p_message IS NOT NULL THEN now() END,
           tries = CASE WHEN p_message IS NULL THEN 99 ELSE tries END
     WHERE id = p_id
$$;

-- Yuborilgan, lekin endi kutilmayotgan (qayerdadir ko'rib chiqilgan) xabarlar: natijasi bilan, bir marta
CREATE FUNCTION app.superadmin_bot_closed()
RETURNS TABLE (chat_id BIGINT, message_id BIGINT, body TEXT, outcome TEXT, reason TEXT)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH done AS (
        SELECT n.id, n.body FROM superadmin_bot_notices n
         WHERE n.sent_at IS NOT NULL AND n.closed_at IS NULL
           AND CASE n.kind WHEN 'signup' THEN NOT EXISTS (SELECT 1 FROM business_signups s
                                                           WHERE s.business_id = n.ref_id AND s.status = 'pending')
                           ELSE NOT EXISTS (SELECT 1 FROM business_location_requests q
                                             WHERE q.id = n.ref_id AND q.status = 'pending') END
         FOR UPDATE SKIP LOCKED
    ), upd AS (
        UPDATE superadmin_bot_notices n SET closed_at = now(), body = NULL FROM done d WHERE n.id = d.id
        RETURNING n.kind, n.ref_id, n.business_id, n.tg_user_id, n.message_id, n.sent_at, d.body
    )
    SELECT a.chat_id, n.message_id, n.body, r.outcome, r.reason
      FROM upd n JOIN superadmin_bot_admins a ON a.tg_user_id = n.tg_user_id
      LEFT JOIN LATERAL (
        (SELECT CASE e.event WHEN 'rejected' THEN 'rejected' ELSE 'approved' END AS outcome,
                nullif(e.details ->> 'reason', '') AS reason
           FROM trial_events e WHERE n.kind = 'signup' AND e.business_id = n.ref_id AND e.event IN ('approved', 'rejected')
          ORDER BY e.id DESC LIMIT 1)
        UNION ALL
        -- Rad etilgan so'rov qatori qoladi; tasdiqlangani o'chadi (audit jurnalida 'approve').
        -- Ikkalasi ham bo'lmasa — direktor joyni qayta yubordi yoki qaytarib oldi
        (SELECT 'rejected', q.reject_reason::text FROM business_location_requests q
          WHERE n.kind = 'location' AND q.id = n.ref_id)
        UNION ALL
        (SELECT CASE l.action WHEN 'approve' THEN 'approved' ELSE 'changed' END, NULL FROM audit_logs l
          WHERE n.kind = 'location' AND l.business_id = n.business_id AND l.entity_type = 'location'
            AND l.action IN ('approve', 'submit') AND l.created_at >= n.sent_at
            AND NOT EXISTS (SELECT 1 FROM business_location_requests q WHERE q.id = n.ref_id)
          ORDER BY l.id LIMIT 1)
      ) r ON TRUE
$$;

-- Yangi ariza yoki natija bo'lishi bilan worker uyg'onadi (60 soniya kutmaydi)
CREATE FUNCTION app.signal_superadmin_bot() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('chronix_notify', 'superadmin_bot');
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION app.signal_superadmin_bot() FROM PUBLIC;
CREATE TRIGGER signal_superadmin_bot AFTER INSERT OR DELETE OR UPDATE OF status ON business_signups
    FOR EACH STATEMENT EXECUTE FUNCTION app.signal_superadmin_bot();
CREATE TRIGGER signal_superadmin_bot AFTER INSERT OR DELETE OR UPDATE OF status ON business_location_requests
    FOR EACH STATEMENT EXECUTE FUNCTION app.signal_superadmin_bot();

REVOKE ALL ON FUNCTION app.superadmin_bot_owner(TEXT, TEXT[]), app.superadmin_bot_link(BIGINT, BIGINT, TEXT, TEXT, TEXT[]),
    app.superadmin_bot_session(BIGINT, TEXT[]), app.superadmin_bot_state(BIGINT, JSONB), app.superadmin_bot_list(TEXT[]),
    app.superadmin_bot_unlink(BIGINT, BIGINT), app.superadmin_bot_due(TEXT[]), app.superadmin_bot_sent(BIGINT, BIGINT, TEXT),
    app.superadmin_bot_closed() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.superadmin_bot_link(BIGINT, BIGINT, TEXT, TEXT, TEXT[]), app.superadmin_bot_session(BIGINT, TEXT[]),
    app.superadmin_bot_state(BIGINT, JSONB), app.superadmin_bot_list(TEXT[]), app.superadmin_bot_unlink(BIGINT, BIGINT) TO app_auth;
GRANT EXECUTE ON FUNCTION app.superadmin_bot_due(TEXT[]), app.superadmin_bot_sent(BIGINT, BIGINT, TEXT),
    app.superadmin_bot_closed() TO app_worker;
