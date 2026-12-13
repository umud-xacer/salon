-- 087: Super Admin kirish xabari ishonchli yetadi va holati aniq ko'rinadi (TZ 2026-12-13).
-- 083 da xabar bir marta yuborilardi: Telegram yoki tarmoq bir lahza ishlamasa — "yuborilmadi" bo'lib qolar, worker
-- yuborish paytida qayta ishga tushsa — abadiy "hali yuborilmagan" turardi.
-- Endi: (1) vaqtinchalik xatoda faqat yetmagan raqamga qayta uriniladi; (2) bot bloklangani alohida holat;
-- (3) muvaffaqiyatsiz urinishlar (parol yoki kod noto'g'ri) ham panelda ko'rinadi — Telegram'ga yuborilmaydi
-- (raqamni bilgan har kim xabar yog'dira olmasin).

-- Keyingi urinish vaqti. Egallanganda 2 daqiqalik "ijara": worker natija yozmay to'xtasa, xabar yo'qolmaydi
ALTER TABLE notifications ADD COLUMN tg_retry_at TIMESTAMPTZ;
CREATE INDEX notifications_superadmin_retry ON notifications (tg_retry_at)
    WHERE tg_retry_at IS NOT NULL AND type = 'superadmin_login';

CREATE OR REPLACE FUNCTION app.claim_superadmin_login()
RETURNS TABLE (id BIGINT, user_id BIGINT, data JSONB, created_at TIMESTAMPTZ)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT n.id FROM notifications n
         WHERE n.type = 'superadmin_login' AND n.created_at > now() - interval '1 hour'
           AND (n.tg_sent_at IS NULL OR n.tg_retry_at <= now())
         ORDER BY n.created_at LIMIT 1 FOR UPDATE SKIP LOCKED
    )
    UPDATE notifications n
       SET tg_sent_at = now(), tg_retry_at = now() + interval '2 minutes',
           data = n.data || jsonb_build_object('tries', coalesce((n.data ->> 'tries')::int, 0) + 1)
      FROM due WHERE n.id = due.id
    RETURNING n.id, n.user_id, n.data, n.created_at
$$;

-- p_retry_after NULL — tugadi; aks holda shuncha soniyadan keyin yana uriniladi
DROP FUNCTION app.superadmin_login_sent(BIGINT, JSONB);
CREATE FUNCTION app.superadmin_login_sent(p_id BIGINT, p_results JSONB, p_retry_after INTEGER DEFAULT NULL) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE notifications
       SET data = data || jsonb_build_object('telegram', p_results),
           tg_retry_at = now() + make_interval(secs => p_retry_after)
     WHERE id = p_id AND type = 'superadmin_login'
$$;

-- Muvaffaqiyatsiz urinish: wrong_password | wrong_code | locked
CREATE FUNCTION app.superadmin_attempt_notice(p_user BIGINT, p_ip TEXT, p_device TEXT, p_reason TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM users WHERE id = p_user AND is_superadmin) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF p_reason NOT IN ('wrong_password', 'wrong_code', 'locked') THEN
        RAISE EXCEPTION 'invalid_reason' USING ERRCODE = '22023';
    END IF;
    DELETE FROM notifications WHERE user_id = p_user AND type = 'superadmin_attempt'
                                AND created_at < now() - interval '90 days';
    INSERT INTO notifications (user_id, type, title, body, data, read_at, tg_sent_at)
    VALUES (p_user, 'superadmin_attempt', 'Super Admin paneliga kirish urinishi',
            concat_ws(', ', left(p_device, 80), 'IP ' || p_ip),
            jsonb_build_object('ip', p_ip, 'device', left(p_device, 80), 'reason', p_reason), now(), now());
END $$;

REVOKE ALL ON FUNCTION app.superadmin_login_sent(BIGINT, JSONB, INTEGER),
                       app.superadmin_attempt_notice(BIGINT, TEXT, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.superadmin_login_sent(BIGINT, JSONB, INTEGER) TO app_worker;
GRANT EXECUTE ON FUNCTION app.superadmin_attempt_notice(BIGINT, TEXT, TEXT, TEXT) TO app_auth;
