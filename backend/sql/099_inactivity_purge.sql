-- 099: 2 oy (60 kun) faol bo'lmagan hisoblar va muassasalarni tozalash (egasi qarori, 2026-12-16).
--
-- Faollik = users.last_seen_at: har kirish VA har sessiya yangilanishi (refresh) — ilovani har kuni ochib, qayta
-- kirmaydigan odam ham faol hisoblanadi (last_login_at faqat kod/parol bilan kirishda yangilanadi — yetarli emas).
--
-- Qoidalar (worker, kuniga bir necha marta tekshiradi; muddatlar app/core/config.py da):
--   * MUASSASA (tarmoq — bosh + filiallar birga): direktor va xodimlarining hech biri 60 kun kirmagan bo'lsa —
--     bitta ogohlantirish (hammasiga Telegram + ilova xabari, Super Admin botiga ro'yxat). Ogohlantirishdan keyin
--     7 kun ichida hech kim kirmasa — muassasa butunlay o'chadi (bronlar, kassa, ombor, rasmlar) va uning
--     xodim/direktor hisoblari ham (boshqa muassasada ishlamasa) tozalanadi.
--   * HISOB (mijoz, xodim): 60 kun kirmagan — ogohlantirish; 7 kun ichida kirmasa — shaxsiy ma'lumoti tozalanadi
--     (ism, telefon, parol, Telegram/Google bog'lanishi, sevimlilar, xabarlar, sessiyalar), kelgusi bronlari bekor.
--     Bronlar, to'lovlar va kassa yozuvlari muassasa hisobotida ismsiz qoladi (aks holda pul hisoboti buziladi).
--   * DIREKTOR hisobi alohida o'chirilmaydi — muassasa qoidasi bo'yicha (faol muassasani egasiz qoldirmaslik uchun).
--   * Super Admin hech qachon.
--   Ogohlantirishdan keyin kirsa — hammasi bekor (ogohlantirish belgisi tozalanadi).

ALTER TABLE users ADD COLUMN last_seen_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN inactivity_warned_at TIMESTAMPTZ;
UPDATE users u
   SET last_seen_at = greatest(u.created_at, u.last_login_at,
                               (SELECT max(r.created_at) FROM refresh_tokens r WHERE r.user_id = u.id));
ALTER TABLE users ALTER COLUMN last_seen_at SET DEFAULT now();
UPDATE users SET last_seen_at = now() WHERE last_seen_at IS NULL;
ALTER TABLE users ALTER COLUMN last_seen_at SET NOT NULL;
-- ORM (app_api) User modelini to'liq o'qiydi — ustun huquqi kerak (sir emas, faqat vaqt)
GRANT SELECT (last_seen_at, inactivity_warned_at) ON users TO app_api;
CREATE INDEX users_last_seen_idx ON users (last_seen_at) WHERE status <> 'deleted';

ALTER TABLE businesses ADD COLUMN inactivity_warned_at TIMESTAMPTZ;


-- ─── Muassasani o'chirish: ichki qism (Super Admin tugmasi ham, worker ham shuni chaqiradi) ─────────────────
CREATE FUNCTION app.delete_business_core(p_id BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE businesses SET parent_id = NULL WHERE parent_id = p_id;
    DELETE FROM reviews          WHERE business_id = p_id;
    DELETE FROM payments         WHERE business_id = p_id;
    DELETE FROM stock_movements  WHERE business_id = p_id;
    DELETE FROM payroll_advances WHERE business_id = p_id;
    DELETE FROM payrolls         WHERE business_id = p_id;
    DELETE FROM appointments     WHERE business_id = p_id;
    DELETE FROM businesses WHERE id = p_id;
    RETURN FOUND;
END $$;
REVOKE ALL ON FUNCTION app.delete_business_core(BIGINT) FROM PUBLIC;

CREATE OR REPLACE FUNCTION app.delete_business(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF NOT app.delete_business_core(p_id) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
END $$;


-- ─── Hisobni tozalash: ichki qism (worker) ─────────────────────────────────────────────────────────────────
CREATE FUNCTION app.purge_user(p_uid BIGINT, p_reason TEXT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_phone TEXT;
BEGIN
    SELECT phone INTO v_phone FROM users WHERE id = p_uid AND status <> 'deleted' AND NOT is_superadmin FOR UPDATE;
    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;
    UPDATE appointments a
       SET status = 'cancelled', cancel_reason = 'Mijoz hisobi faolsizlik sababli o''chirildi', updated_at = now()
     WHERE a.status IN ('pending', 'confirmed') AND a.starts_at > now()
       AND a.client_id IN (SELECT id FROM business_clients WHERE user_id = p_uid);
    UPDATE business_members SET is_active = FALSE, is_bookable = FALSE WHERE user_id = p_uid;

    DELETE FROM favorites           WHERE user_id = p_uid;
    DELETE FROM favorite_businesses WHERE user_id = p_uid;
    DELETE FROM notifications       WHERE user_id = p_uid;
    DELETE FROM device_tokens       WHERE user_id = p_uid;
    DELETE FROM refresh_tokens      WHERE user_id = p_uid;
    DELETE FROM user_identities     WHERE user_id = p_uid;
    DELETE FROM otp_codes           WHERE phone = v_phone;
    DELETE FROM telegram_logins     WHERE phone = v_phone;
    UPDATE business_clients SET user_id = NULL WHERE user_id = p_uid;

    UPDATE users
       SET status = 'deleted',
           phone = '+9980' || lpad(p_uid::TEXT, 8, '0'),
           full_name = '', email = NULL, avatar_url = NULL, birth_date = NULL, gender = NULL,
           backup_phone = NULL, password_hash = NULL, must_change_password = FALSE,
           token_version = token_version + 1, inactivity_warned_at = NULL
     WHERE id = p_uid;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, NULL, 'purge', 'user', p_uid, jsonb_build_object('reason', p_reason));
    RETURN TRUE;
END $$;
REVOKE ALL ON FUNCTION app.purge_user(BIGINT, TEXT) FROM PUBLIC;


-- ─── Faolsizlar ro'yxati ────────────────────────────────────────────────────────────────────────────────────
-- Muassasa = tarmoq boshi (filiallar bilan birga). Oxirgi faollik — tarmoqdagi faol a'zolarning eng so'nggi
-- last_seen_at; a'zosi yo'q bo'lsa — muassasa yaratilgan vaqt. Yangi muassasa 60 kun "faol" hisoblanadi.
-- stage: warn — ogohlantirish kerak; purge — ogohlantirilgan, muddat o'tdi, hech kim kirmadi.
CREATE FUNCTION app.inactive_businesses(p_days INTEGER, p_grace INTEGER)
RETURNS TABLE (business_id BIGINT, name TEXT, stage TEXT, last_seen TIMESTAMPTZ, warned_at TIMESTAMPTZ,
               branch_ids BIGINT[], people JSONB)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH chain AS (
        SELECT h.id AS head, h.name, h.created_at, h.inactivity_warned_at,
               array_agg(DISTINCT b.id) FILTER (WHERE b.id <> h.id) AS branches,
               array_agg(DISTINCT b.id) AS ids
          FROM businesses h JOIN businesses b ON b.id = h.id OR b.parent_id = h.id
         WHERE h.parent_id IS NULL
         GROUP BY h.id),
    act AS (
        SELECT c.*,
               greatest(c.created_at, (SELECT max(u.last_seen_at)
                                         FROM business_members m JOIN users u ON u.id = m.user_id
                                        WHERE m.business_id = ANY (c.ids) AND m.is_active AND u.status <> 'deleted')) AS seen
          FROM chain c)
    SELECT a.head, a.name::text,
           CASE WHEN a.inactivity_warned_at IS NULL OR a.inactivity_warned_at < a.seen THEN 'warn' ELSE 'purge' END,
           a.seen, a.inactivity_warned_at, coalesce(a.branches, '{}'),
           coalesce((SELECT jsonb_agg(DISTINCT jsonb_build_object(
                        'user_id', u.id, 'role', m.role::text,
                        'chat_id', (SELECT i.chat_id FROM user_identities i WHERE i.user_id = u.id
                                       AND i.provider = 'telegram' AND i.chat_id IS NOT NULL ORDER BY i.id LIMIT 1)))
                       FROM business_members m JOIN users u ON u.id = m.user_id
                      WHERE m.business_id = ANY (a.ids) AND m.is_active AND u.status <> 'deleted' AND NOT u.is_superadmin),
                    '[]'::jsonb)
      FROM act a
     WHERE a.seen < now() - make_interval(days => p_days)
       AND (a.inactivity_warned_at IS NULL OR a.inactivity_warned_at < a.seen
            OR a.inactivity_warned_at <= now() - make_interval(days => p_grace))
     ORDER BY a.seen;
$$;
REVOKE ALL ON FUNCTION app.inactive_businesses(INTEGER, INTEGER) FROM PUBLIC;

-- Hisoblar: mijoz va xodim. Direktor (biror mavjud muassasaning faol egasi) — muassasa qoidasi bilan; Super Admin — hech qachon.
CREATE FUNCTION app.inactive_users(p_days INTEGER, p_grace INTEGER)
RETURNS TABLE (user_id BIGINT, stage TEXT, last_seen TIMESTAMPTZ, is_staff BOOLEAN, chat_id BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT u.id,
           CASE WHEN u.inactivity_warned_at IS NULL OR u.inactivity_warned_at < u.last_seen_at THEN 'warn' ELSE 'purge' END,
           u.last_seen_at,
           EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = u.id AND m.is_active),
           (SELECT i.chat_id FROM user_identities i WHERE i.user_id = u.id AND i.provider = 'telegram'
               AND i.chat_id IS NOT NULL ORDER BY i.id LIMIT 1)
      FROM users u
     WHERE u.status <> 'deleted' AND NOT u.is_superadmin
       AND u.last_seen_at < now() - make_interval(days => p_days)
       AND NOT EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = u.id AND m.is_active AND m.role = 'owner')
       AND (u.inactivity_warned_at IS NULL OR u.inactivity_warned_at < u.last_seen_at
            OR u.inactivity_warned_at <= now() - make_interval(days => p_grace))
     ORDER BY u.last_seen_at;
$$;
REVOKE ALL ON FUNCTION app.inactive_users(INTEGER, INTEGER) FROM PUBLIC;


-- ─── Ogohlantirish belgisi + ilova ichidagi xabar ───────────────────────────────────────────────────────────
CREATE FUNCTION app.inactivity_warn_business(p_head BIGINT, p_text TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE businesses SET inactivity_warned_at = now() WHERE id = p_head;
    INSERT INTO notifications (user_id, business_id, type, title, body)
    SELECT DISTINCT m.user_id, p_head, 'inactivity_warning', 'Muassasa o''chirilishi haqida ogohlantirish', p_text
      FROM business_members m JOIN businesses b ON b.id = m.business_id
     WHERE (b.id = p_head OR b.parent_id = p_head) AND m.is_active;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_head, NULL, 'inactivity_warning', 'business', p_head, '{}'::jsonb);
END $$;
REVOKE ALL ON FUNCTION app.inactivity_warn_business(BIGINT, TEXT) FROM PUBLIC;

CREATE FUNCTION app.inactivity_warn_user(p_uid BIGINT, p_text TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE users SET inactivity_warned_at = now() WHERE id = p_uid;
    INSERT INTO notifications (user_id, type, title, body)
    VALUES (p_uid, 'inactivity_warning', 'Hisobingiz o''chirilishi haqida ogohlantirish', p_text);
END $$;
REVOKE ALL ON FUNCTION app.inactivity_warn_user(BIGINT, TEXT) FROM PUBLIC;


-- ─── Muassasani (tarmoq bilan) o'chirish + xodim/direktor hisoblari ─────────────────────────────────────────
-- Qayta tekshiradi: oxirgi lahzada kimdir kirgan bo'lsa — o'chirmaydi. Qaytaradi: o'chirilgan muassasa id'lari.
CREATE FUNCTION app.purge_business(p_head BIGINT, p_days INTEGER, p_grace INTEGER) RETURNS BIGINT[]
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_row   RECORD;
    v_ids   BIGINT[];
    v_users BIGINT[];
    v_uid   BIGINT;
BEGIN
    SELECT * INTO v_row FROM app.inactive_businesses(p_days, p_grace) x WHERE x.business_id = p_head AND x.stage = 'purge';
    IF NOT FOUND THEN
        RETURN '{}';
    END IF;
    v_ids := v_row.branch_ids || p_head;                    -- filiallar avval, bosh oxirida
    SELECT array_agg(DISTINCT m.user_id) INTO v_users FROM business_members m WHERE m.business_id = ANY (v_ids);
    FOREACH v_uid IN ARRAY v_ids LOOP
        PERFORM app.delete_business_core(v_uid);
    END LOOP;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, NULL, 'purge', 'business', p_head,
            jsonb_build_object('name', v_row.name, 'ids', v_ids, 'last_seen', v_row.last_seen, 'reason', 'inactive'));
    -- Xodim va direktor hisoblari: boshqa muassasada faol ishlamasa — tozalanadi
    FOREACH v_uid IN ARRAY coalesce(v_users, '{}') LOOP
        IF NOT EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = v_uid AND m.is_active) THEN
            PERFORM app.purge_user(v_uid, 'business_inactive');
        END IF;
    END LOOP;
    RETURN v_ids;
END $$;
REVOKE ALL ON FUNCTION app.purge_business(BIGINT, INTEGER, INTEGER) FROM PUBLIC;

-- Hisobni o'chirish (qayta tekshirib): oxirgi lahzada kirgan bo'lsa — yo'q
CREATE FUNCTION app.purge_inactive_user(p_uid BIGINT, p_days INTEGER, p_grace INTEGER) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.inactive_users(p_days, p_grace) x WHERE x.user_id = p_uid AND x.stage = 'purge') THEN
        RETURN FALSE;
    END IF;
    RETURN app.purge_user(p_uid, 'inactive');
END $$;
REVOKE ALL ON FUNCTION app.purge_inactive_user(BIGINT, INTEGER, INTEGER) FROM PUBLIC;

GRANT EXECUTE ON FUNCTION app.inactive_businesses(INTEGER, INTEGER), app.inactive_users(INTEGER, INTEGER),
    app.inactivity_warn_business(BIGINT, TEXT), app.inactivity_warn_user(BIGINT, TEXT),
    app.purge_business(BIGINT, INTEGER, INTEGER), app.purge_inactive_user(BIGINT, INTEGER, INTEGER) TO app_worker;
