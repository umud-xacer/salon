-- 091: direktor o'z parolini o'zi almashtiradi, Super Admin buni ko'radi (TZ 2026-12-13).
-- 022 dagi qaror ("parolni faqat rahbar beradi") direktorga endi tegishli emas; xodimlarga avvalgidek amal qiladi.
-- Parolning o'zi hech qayerga yozilmaydi: jurnalda faqat kim, qachon, qaysi muassasa va qurilma.

-- O'zi almashtira oladimi: rahbari yo'qlar (mijoz, Super Admin) va kamida bitta muassasaning faol direktori
CREATE FUNCTION app.password_self_allowed(p_user BIGINT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT NOT app.password_managed(p_user)
        OR EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = p_user AND m.is_active AND m.role = 'owner');
$$;

-- Parol yozilgan tranzaksiyaning o'zida chaqiriladi: jurnalsiz almashtirish bo'lmaydi.
-- Direktor — har bir muassasasiga (filial asosiysi bilan birga bo'lsa, faqat asosiysiga); Super Admin — platformaga;
-- oddiy mijozning paroli jurnalga yozilmaydi.
CREATE FUNCTION app.note_password_change(p_user BIGINT, p_ip TEXT, p_device TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH own AS (
        SELECT b.id, b.parent_id FROM business_members m JOIN businesses b ON b.id = m.business_id
         WHERE m.user_id = p_user AND m.is_active AND m.role = 'owner'
    ), target AS (
        SELECT o.id FROM own o WHERE o.parent_id IS NULL OR o.parent_id NOT IN (SELECT x.id FROM own x)
        UNION ALL
        SELECT NULL FROM users u WHERE u.id = p_user AND u.is_superadmin
    )
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes, ip)
    SELECT t.id, p_user, 'password_self', 'password', NULL,
           jsonb_strip_nulls(jsonb_build_object('device', left(p_device, 80), 'ip', p_ip)), p_ip::inet
      FROM target t;
$$;

-- Super Admin ro'yxati: "hozirgi parolni direktorning o'zi almashtirganmi"
CREATE INDEX audit_logs_password_self ON audit_logs (user_id, created_at DESC) WHERE action = 'password_self';

REVOKE ALL ON FUNCTION app.password_self_allowed(BIGINT), app.note_password_change(BIGINT, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.password_self_allowed(BIGINT), app.note_password_change(BIGINT, TEXT, TEXT) TO app_auth;
