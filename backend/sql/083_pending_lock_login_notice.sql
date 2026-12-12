-- ════════════════════════════════════════════════════════════════════════════
--  1) Super Admin tasdiqlamagan muassasa bazada ham yopiq  2) Super Admin kirishi haqida xabar (TZ 2026-12-12)
--
--  1) Kutilayotgan ('pending') muassasa direktorini faqat veb-oyna to'xtatardi: has_perm 'pending' ga ham huquq
--     berardi, ya'ni API/mobil orqali xizmat, xodim, bron qo'shsa bo'lardi. Eng yomoni — app.create_branch filialni
--     darrov 'active' ochadi: tasdiqsiz ishlaydigan muassasa. Endi huquq faqat 'active' muassasada.
--     Ochiq qoladi: o'z arizasi holati (/onboarding), /auth/me, profil, chiqish. Super Admin'ga ta'siri yo'q.
--  2) Kirishda faqat kod tanlangan BITTA raqamga borardi; kirilgani haqida xabar yo'q edi. Endi har bir muvaffaqiyatli
--     kirish panelga yoziladi (notifications) va worker uni ikkala raqam Telegram'iga yuboradi.
-- ════════════════════════════════════════════════════════════════════════════

-- ─── 1) Tasdiqlanmagan muassasa ─────────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION app.business_operational(p_business BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM businesses
                    WHERE id = p_business AND status = 'active'
                      AND app.subscription_ok(is_active, subscription_ends_at))
$$;

-- 042 dagi ta'rif; farqi faqat b.status = 'active'
CREATE OR REPLACE FUNCTION app.has_perm(p_business BIGINT, p_perm TEXT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT app.is_superadmin() OR EXISTS (
        SELECT 1
          FROM business_members m
          JOIN businesses b ON b.id = m.business_id AND b.status = 'active'
                           AND app.subscription_ok(b.is_active, b.subscription_ends_at)
          JOIN users u      ON u.id = m.user_id     AND u.status = 'active'
         WHERE m.business_id = p_business
           AND m.user_id = app.uid()
           AND m.is_active
           AND coalesce(
                 (SELECT mp.granted FROM member_permissions mp
                   WHERE mp.member_id = m.id AND mp.permission_code = p_perm),
                 EXISTS (SELECT 1 FROM role_permissions rp
                          WHERE rp.role = m.role AND rp.permission_code = p_perm))
           AND app.module_enabled(p_business, (SELECT module_code FROM permissions WHERE code = p_perm))
           AND NOT app.reception_locked(m.role, p_business, p_perm)
    )
$$;

-- 043 dagi ta'rif; farqi faqat b.status = 'active' (tasdiqlanmagan arizaga to'lov ham, filial ham ochilmaydi)
CREATE OR REPLACE FUNCTION app.billing_owner(p_business BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT EXISTS (
        SELECT 1 FROM business_members m
          JOIN businesses b ON b.id = m.business_id AND b.status = 'active'
          JOIN users u      ON u.id = m.user_id AND u.status = 'active'
         WHERE m.business_id IN (p_business, app.chain_head(p_business))
           AND m.user_id = app.uid() AND m.role = 'owner' AND m.is_active
           AND EXISTS (SELECT 1 FROM business_members hm
                        WHERE hm.business_id = app.chain_head(p_business) AND hm.user_id = app.uid()
                          AND hm.role = 'owner' AND hm.is_active))
$$;


-- ─── 2) Super Admin kirishi haqida xabar ────────────────────────────────────────────────────────
ALTER TABLE login_challenges ADD COLUMN sent_to VARCHAR(24);      -- kod ketgan raqam (yashirilgan ko'rinishda)

CREATE INDEX notifications_superadmin_login ON notifications (created_at)
    WHERE tg_sent_at IS NULL AND type = 'superadmin_login';

-- Kirish jarayoni (app_auth) token berilgan tranzaksiyaning o'zida yozadi: yozuvsiz kirish bo'lmaydi.
-- Faqat Super Admin uchun ishlaydi — boshqa odamga xabar yozib bo'lmaydi.
CREATE FUNCTION app.superadmin_login_notice(p_user BIGINT, p_ip TEXT, p_device TEXT, p_code_to TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users WHERE id = p_user AND is_superadmin) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    INSERT INTO notifications (user_id, type, title, body, data)
    VALUES (p_user, 'superadmin_login', 'Super Admin paneliga kirildi',
            concat_ws(', ', left(p_device, 80), 'IP ' || p_ip),
            jsonb_build_object('ip', p_ip, 'device', left(p_device, 80), 'code_to', p_code_to));
END $$;

-- Ikkala raqamning Telegram holati: ok | unverified | mismatch | off | no_account. chat_id faqat yuborsa bo'ladiganida
-- (mismatch — boshqa raqamli Telegram ulangan: unga xavfsizlik xabari ketmaydi).
CREATE FUNCTION app.superadmin_login_targets(p_user BIGINT, p_extra TEXT[])
RETURNS TABLE (phone TEXT, user_id BIGINT, status TEXT, chat_id BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH nums AS (
        SELECT u.phone::text AS phone, 0 AS ord FROM users u WHERE u.id = p_user AND u.is_superadmin
        UNION ALL
        SELECT x.phone, min(x.ord)::int FROM unnest(p_extra) WITH ORDINALITY x(phone, ord)
         WHERE EXISTS (SELECT 1 FROM users u WHERE u.id = p_user AND u.is_superadmin AND u.phone <> x.phone)
         GROUP BY x.phone
    ), s AS (
        SELECT n.phone, n.ord, u.id AS user_id, i.chat_id,
               CASE WHEN u.id IS NULL THEN 'no_account' WHEN i.id IS NULL THEN 'off'
                    WHEN i.tg_phone IS NULL THEN 'unverified' WHEN i.tg_phone = u.phone THEN 'ok'
                    ELSE 'mismatch' END AS status
          FROM nums n
          LEFT JOIN users u ON u.phone = n.phone AND u.status = 'active'
          LEFT JOIN user_identities i ON i.user_id = u.id AND i.provider = 'telegram' AND i.chat_id IS NOT NULL
    )
    SELECT s.phone, s.user_id, s.status, CASE WHEN s.status IN ('ok', 'unverified') THEN s.chat_id END
      FROM s ORDER BY s.ord
$$;

-- Worker: navbatdagi kirishni egallaydi (yuborishdan OLDIN — ikki marta ketmaydi), so'ng natijani yozadi
CREATE FUNCTION app.claim_superadmin_login() RETURNS TABLE (id BIGINT, user_id BIGINT, data JSONB, created_at TIMESTAMPTZ)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT n.id FROM notifications n
         WHERE n.tg_sent_at IS NULL AND n.type = 'superadmin_login' AND n.created_at > now() - interval '1 hour'
         ORDER BY n.created_at LIMIT 1 FOR UPDATE SKIP LOCKED
    )
    UPDATE notifications n SET tg_sent_at = now() FROM due WHERE n.id = due.id
    RETURNING n.id, n.user_id, n.data, n.created_at
$$;

CREATE FUNCTION app.superadmin_login_sent(p_id BIGINT, p_results JSONB) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE notifications SET data = data || jsonb_build_object('telegram', p_results)
     WHERE id = p_id AND type = 'superadmin_login'
$$;

REVOKE ALL ON FUNCTION app.superadmin_login_notice(BIGINT, TEXT, TEXT, TEXT), app.superadmin_login_targets(BIGINT, TEXT[]),
                       app.claim_superadmin_login(), app.superadmin_login_sent(BIGINT, JSONB) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.superadmin_login_notice(BIGINT, TEXT, TEXT, TEXT) TO app_auth;
GRANT EXECUTE ON FUNCTION app.superadmin_login_targets(BIGINT, TEXT[]) TO app_auth, app_worker;
GRANT EXECUTE ON FUNCTION app.claim_superadmin_login(), app.superadmin_login_sent(BIGINT, JSONB) TO app_worker;
