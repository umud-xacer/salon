-- 100: faolsizlik xabarlari uch tomonga (egasi, 2026-12-16): Super Admin boti, muassasa direktori, odamning o'zi.
-- inactive_users endi ism, telefon va (xodim bo'lsa) ishlaydigan muassasalari direktorlarining Telegram chatini beradi —
-- xabar hisob tozalanishidan OLDIN olinadi (tozalashda Telegram bog'lanishi o'chadi).
DROP FUNCTION app.inactive_users(INTEGER, INTEGER);
CREATE FUNCTION app.inactive_users(p_days INTEGER, p_grace INTEGER)
RETURNS TABLE (user_id BIGINT, stage TEXT, last_seen TIMESTAMPTZ, is_staff BOOLEAN, chat_id BIGINT,
               full_name TEXT, phone TEXT, directors JSONB)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT u.id,
           CASE WHEN u.inactivity_warned_at IS NULL OR u.inactivity_warned_at < u.last_seen_at THEN 'warn' ELSE 'purge' END,
           u.last_seen_at,
           EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = u.id AND m.is_active),
           (SELECT i.chat_id FROM user_identities i WHERE i.user_id = u.id AND i.provider = 'telegram'
               AND i.chat_id IS NOT NULL ORDER BY i.id LIMIT 1),
           u.full_name::text, u.phone::text,
           coalesce((SELECT jsonb_agg(jsonb_build_object(
                        'business_id', b.id, 'business', b.name, 'role', m.role::text,
                        'chat_id', (SELECT i.chat_id FROM business_members o JOIN user_identities i ON i.user_id = o.user_id
                                     WHERE o.business_id = b.id AND o.role = 'owner' AND o.is_active
                                       AND i.provider = 'telegram' AND i.chat_id IS NOT NULL ORDER BY i.id LIMIT 1))
                        ORDER BY b.id)
                       FROM business_members m JOIN businesses b ON b.id = m.business_id
                      WHERE m.user_id = u.id AND m.is_active), '[]'::jsonb)
      FROM users u
     WHERE u.status <> 'deleted' AND NOT u.is_superadmin
       AND u.last_seen_at < now() - make_interval(days => p_days)
       AND NOT EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = u.id AND m.is_active AND m.role = 'owner')
       AND (u.inactivity_warned_at IS NULL OR u.inactivity_warned_at < u.last_seen_at
            OR u.inactivity_warned_at <= now() - make_interval(days => p_grace))
     ORDER BY u.last_seen_at;
$$;
REVOKE ALL ON FUNCTION app.inactive_users(INTEGER, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.inactive_users(INTEGER, INTEGER) TO app_worker;
