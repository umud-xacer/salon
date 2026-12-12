-- ════════════════════════════════════════════════════════════════════════════
--  Telegram ulashda raqam tekshiriladi (TZ 2026-12-12)
--
--  078 da havolani ochib "Start" bosgan HAR QANDAY Telegram hisobi ulanardi: xodim boshqa raqamli Telegram'da
--  bo'lsa ham "Telegram ulangan" chiqardi (bron xabarlari va kirish kodlari o'sha begona hisobga ketardi).
--  Telegram raqamni bot'ga faqat foydalanuvchi o'z kontaktini ulashsa beradi, shuning uchun:
--    /start <nonce>  -> telegram_link_open: so'rov shu Telegram'ga biriktiriladi, bot kontakt so'raydi;
--    kontakt         -> telegram_link_contact: raqam = users.phone bo'lsagina ulanadi, aks holda 'mismatch'.
--  user_identities.tg_phone — Telegram'ning tasdiqlangan raqami:
--    = users.phone -> 'ok';  boshqa -> 'mismatch';  NULL -> 'unverified' (078 orqali raqamsiz ulangan).
--  Raqamsiz ulanganlarning xabarlari to'xtatilmaydi — panel raqamni tasdiqlashni so'raydi.
-- ════════════════════════════════════════════════════════════════════════════

ALTER TABLE user_identities ADD COLUMN tg_phone VARCHAR(16) CHECK (app.phone_ok(tg_phone));

-- Mavjudlar: "Telegram orqali kirish" raqamni kontakt bilan tasdiqlagan. 078 havolasi bilan ulanganlar esa
-- tasdiqlanmagan — bog'lanish va 'telegram_linked' jurnal yozuvi bitta tranzaksiyada (bir xil vaqt) yozilgan.
UPDATE user_identities i SET tg_phone = u.phone
  FROM users u
 WHERE u.id = i.user_id AND i.provider = 'telegram'
   AND NOT EXISTS (SELECT 1 FROM audit_logs a
                    WHERE a.user_id = i.user_id AND a.action = 'telegram_linked' AND a.created_at = i.created_at);

ALTER TABLE telegram_logins DROP CONSTRAINT telegram_logins_status_check;
ALTER TABLE telegram_logins ADD CONSTRAINT telegram_logins_status_check
    CHECK (status IN ('pending', 'ready', 'used', 'mismatch'));
-- Ulash so'rovi hech qachon kirish tokeniga aylanmaydi ('ready' — faqat kirish uchun)
ALTER TABLE telegram_logins ADD CONSTRAINT telegram_logins_link_not_login
    CHECK (link_user_id IS NULL OR status <> 'ready');

DROP FUNCTION app.telegram_link_finish(TEXT, BIGINT, BIGINT);
DROP FUNCTION app.my_telegram_linked();

-- Bot /start <nonce> oldi. 'ask' — kontakt so'raladi | 'expired' | NULL (bu ulash emas — oddiy kirish).
-- Xato hisobda ochib, keyin to'g'risiga o'tib shu havolani qayta ochsa bo'ladi: baribir raqam hal qiladi.
CREATE FUNCTION app.telegram_link_open(p_nonce_hash TEXT, p_tg_user BIGINT, p_chat BIGINT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    r telegram_logins%ROWTYPE;
BEGIN
    SELECT * INTO r FROM telegram_logins WHERE nonce_hash = p_nonce_hash FOR UPDATE;
    IF NOT FOUND OR r.link_user_id IS NULL THEN
        RETURN NULL;
    END IF;
    IF r.status <> 'pending' OR r.expires_at <= now() THEN
        RETURN 'expired';
    END IF;
    UPDATE telegram_logins SET tg_user_id = p_tg_user, tg_chat_id = p_chat WHERE id = r.id;
    RETURN 'ask';
END $$;

-- Bot foydalanuvchining O'Z kontaktini oldi (contact.user_id = from.id API'da tekshirilgan).
-- result: 'linked' | 'mismatch' | 'expired'; qator yo'q — bu ulash emas, kirish so'rovi.
-- expected — profil raqami (bot uni yashirilgan holda ko'rsatadi), was_linked — shu hisob hozir ham ulangan.
CREATE FUNCTION app.telegram_link_contact(p_tg_user BIGINT, p_phone TEXT)
RETURNS TABLE (result TEXT, expected TEXT, was_linked BOOLEAN)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    r       telegram_logins%ROWTYPE;
    v_phone TEXT;
    v_was   BOOLEAN;
BEGIN
    SELECT * INTO r FROM telegram_logins t
     WHERE t.tg_user_id = p_tg_user ORDER BY t.created_at DESC, t.id DESC LIMIT 1 FOR UPDATE;
    IF NOT FOUND OR r.link_user_id IS NULL OR r.status <> 'pending' THEN
        RETURN;
    END IF;
    SELECT u.phone INTO v_phone FROM users u WHERE u.id = r.link_user_id AND u.status = 'active';
    IF v_phone IS NULL OR r.expires_at <= now() THEN
        RETURN QUERY SELECT 'expired'::text, NULL::text, FALSE;
        RETURN;
    END IF;

    IF v_phone <> p_phone THEN
        UPDATE telegram_logins SET status = 'mismatch', phone = p_phone WHERE id = r.id;
        -- Aynan shu hisob ilgari raqamsiz ulangan bo'lsa — endi noto'g'riligi aniq, panel ogohlantiradi
        UPDATE user_identities i SET tg_phone = p_phone
         WHERE i.user_id = r.link_user_id AND i.provider = 'telegram' AND i.subject = p_tg_user::text;
        v_was := FOUND;
        INSERT INTO audit_logs (user_id, action, entity_type, entity_id)
        VALUES (r.link_user_id, 'telegram_mismatch', 'user', r.link_user_id);
        RETURN QUERY SELECT 'mismatch'::text, v_phone, v_was;
        RETURN;
    END IF;

    UPDATE telegram_logins SET status = 'used', phone = p_phone WHERE id = r.id;
    -- Telegram hisobi bitta Chronix foydalanuvchisiga (kirishdagi qoida bilan bir xil)
    DELETE FROM user_identities i
     WHERE i.provider = 'telegram' AND (i.user_id = r.link_user_id OR i.subject = p_tg_user::text);
    INSERT INTO user_identities (user_id, provider, subject, chat_id, tg_phone)
    VALUES (r.link_user_id, 'telegram', p_tg_user::text, r.tg_chat_id, p_phone);
    INSERT INTO audit_logs (user_id, action, entity_type, entity_id)
    VALUES (r.link_user_id, 'telegram_linked', 'user', r.link_user_id);
    RETURN QUERY SELECT 'linked'::text, v_phone, TRUE;
END $$;

-- Panel/ilova: o'z holati. tg_phone — mos kelmagan Telegram raqami (ulangan yoki oxirgi 24 soatdagi urinish)
CREATE FUNCTION app.my_telegram_status() RETURNS TABLE (status TEXT, phone TEXT, tg_phone TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH s AS (
        SELECT u.id, u.phone::text AS phone, i.tg_phone::text AS tg_phone,
               CASE WHEN i.id IS NULL THEN 'off' WHEN i.tg_phone IS NULL THEN 'unverified'
                    WHEN i.tg_phone = u.phone THEN 'ok' ELSE 'mismatch' END AS status
          FROM users u
          LEFT JOIN user_identities i ON i.user_id = u.id AND i.provider = 'telegram' AND i.chat_id IS NOT NULL
         WHERE u.id = app.uid()
    )
    SELECT s.status, s.phone,
           CASE s.status
                WHEN 'mismatch' THEN s.tg_phone
                WHEN 'ok' THEN NULL
                ELSE (SELECT CASE WHEN l.status = 'mismatch' THEN l.phone::text END FROM telegram_logins l
                       WHERE l.link_user_id = s.id AND l.status <> 'pending' AND l.expires_at > now() - interval '1 day'
                       ORDER BY l.created_at DESC, l.id DESC LIMIT 1)
           END
      FROM s
$$;

-- O'z Telegram'ini uzish. Super Admin'ga yopiq: kirish kodi faqat Telegram'ga keladi — o'zini qulflab qo'ymasin
CREATE FUNCTION app.telegram_unlink() RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF app.uid() IS NULL OR app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    -- Ochiq so'rov va eski ogohlantirish ham yopiladi (10 daqiqalik urinishlar hisobi saqlanadi)
    UPDATE telegram_logins SET expires_at = now() - interval '2 days' WHERE link_user_id = app.uid();
    DELETE FROM user_identities WHERE user_id = app.uid() AND provider = 'telegram';
    IF FOUND THEN
        INSERT INTO audit_logs (user_id, action, entity_type, entity_id)
        VALUES (app.uid(), 'telegram_unlinked', 'user', app.uid());
    END IF;
END $$;

REVOKE ALL ON FUNCTION app.telegram_link_open(TEXT, BIGINT, BIGINT), app.telegram_link_contact(BIGINT, TEXT),
                       app.my_telegram_status(), app.telegram_unlink() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.telegram_link_open(TEXT, BIGINT, BIGINT), app.telegram_link_contact(BIGINT, TEXT) TO app_auth;
GRANT EXECUTE ON FUNCTION app.my_telegram_status(), app.telegram_unlink() TO app_api;
