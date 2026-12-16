-- ════════════════════════════════════════════════════════════════════════════
--  Yordam boti (TZ 2026-12-16, 2-bosqich): qaysi akkauntda muammo + bog'lanish telefoni
--  * contact — endi kirgan foydalanuvchi uchun ham saqlanadi (boshqa raqamdan bog'lanish so'ralsa)
--  * about_phone — murojaat boshqa akkaunt haqida bo'lsa, o'sha akkaunt raqami (matndan yoki alohida maydondan).
--    Faqat Super Admin ko'radi (support_tickets RLS); foydalanuvchiga qaytmaydi.
-- ════════════════════════════════════════════════════════════════════════════
ALTER TABLE support_tickets ADD COLUMN about_phone VARCHAR(16)
    CHECK (about_phone IS NULL OR about_phone ~ '^\+\d{9,15}$');

DROP FUNCTION app.support_create(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT);

CREATE FUNCTION app.support_create(p_platform TEXT, p_category TEXT, p_screen TEXT, p_version TEXT, p_device TEXT,
                                   p_message TEXT, p_contact TEXT, p_key_hash TEXT, p_ip_hash TEXT, p_about_phone TEXT)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_uid BIGINT := app.uid();
    v_id  BIGINT;
BEGIN
    IF v_uid IS NULL AND (p_key_hash IS NULL OR p_ip_hash IS NULL) THEN
        RAISE EXCEPTION 'mehmon murojaati kalit va IP bilan' USING ERRCODE = '42501';
    END IF;
    IF v_uid IS NOT NULL THEN
        IF (SELECT count(*) FROM support_tickets WHERE user_id = v_uid AND created_at > now() - interval '1 hour') >= 5 THEN
            RAISE EXCEPTION 'support_rate' USING ERRCODE = 'P0429';
        END IF;
    ELSIF (SELECT count(*) FROM support_tickets WHERE ip_hash = p_ip_hash AND created_at > now() - interval '1 hour') >= 3 THEN
        RAISE EXCEPTION 'support_rate' USING ERRCODE = 'P0429';
    END IF;
    INSERT INTO support_tickets (user_id, key_hash, ip_hash, platform, category, screen, app_version, device, message,
                                 contact, about_phone)
    VALUES (v_uid, CASE WHEN v_uid IS NULL THEN p_key_hash END, p_ip_hash, p_platform, p_category,
            left(nullif(btrim(p_screen), ''), 80), left(nullif(btrim(p_version), ''), 40),
            left(nullif(btrim(p_device), ''), 120), btrim(p_message), left(nullif(btrim(p_contact), ''), 40),
            nullif(btrim(p_about_phone), ''))
    RETURNING id INTO v_id;
    PERFORM pg_notify('chronix_notify', 'support');
    RETURN v_id;
END $$;

-- Telegram xabari: kim (akkaunt), bog'lanish raqami va murojaat qaysi akkaunt haqida
DROP FUNCTION app.support_tg_due();
CREATE FUNCTION app.support_tg_due()
RETURNS TABLE (id BIGINT, platform TEXT, category TEXT, screen TEXT, app_version TEXT, device TEXT, message TEXT,
               who TEXT, created_at TIMESTAMPTZ, contact TEXT, about TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT t.id, t.platform, t.category, t.screen, t.app_version, t.device, t.message,
           CASE WHEN u.id IS NOT NULL THEN 'Akkaunt #' || u.id || ' · ' || coalesce(nullif(u.full_name, ''), 'Ismsiz')
                                           || ' · ' || u.phone
                ELSE 'Mehmon (kirmagan)' END,
           t.created_at, t.contact,
           CASE WHEN t.about_phone IS NOT NULL THEN t.about_phone || coalesce(' · akkaunt #' || a.id || ' · '
                                                    || coalesce(nullif(a.full_name, ''), 'Ismsiz'), ' · akkaunt topilmadi') END
      FROM support_tickets t
      LEFT JOIN users u ON u.id = t.user_id
      LEFT JOIN users a ON a.phone = t.about_phone AND a.status <> 'deleted'
     WHERE t.tg_sent_at IS NULL AND t.created_at > now() - interval '2 days'
     ORDER BY t.id LIMIT 50
$$;

REVOKE ALL ON FUNCTION app.support_create(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT),
                       app.support_tg_due() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.support_create(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT) TO app_api;
GRANT EXECUTE ON FUNCTION app.support_tg_due() TO app_worker;
