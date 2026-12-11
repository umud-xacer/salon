-- ════════════════════════════════════════════════════════════════════════════
--  Xodimga "Yangi bron" xabari telefon uyqu/fon holatida ham yetsin (TZ 2026-12-11)
--
--  Muammo: xabar faqat Expo push orqali ketardi va worker har 60 soniyada bir aylanardi. Android ilovada
--  Firebase (FCM) hali ulanmagan — push tokeni olinmaydi, ya'ni ekran o'chiq bo'lsa xabar umuman kelmasdi.
--  Yechim (bazadagi qism):
--   1) Mutaxassisga yozilgan bron xabarlari (yangi / bekor / vaqti o'zgardi) Telegram'ga ham nusxa sifatida
--      ketadi — Telegram ilovasining o'z push'i bor, ekran o'chiq bo'lsa ham keladi. Bir xabar bir marta.
--   2) notifications ga yozuv tushishi bilan pg_notify — worker 60 soniya kutmasdan darhol yuboradi.
--   3) Xodim ilova/paneldan o'z Telegram'ini bir bosishda ulaydi (raqam yuborish shart emas): bir martalik
--      maxfiy havola faqat tizimga kirgan foydalanuvchining o'ziga beriladi.
-- ════════════════════════════════════════════════════════════════════════════

-- ─── 1) Telegram nusxasi ────────────────────────────────────────────────────────────────────────
ALTER TABLE notifications ADD COLUMN tg_sent_at TIMESTAMPTZ;
CREATE INDEX notifications_staff_tg ON notifications (created_at)
    WHERE tg_sent_at IS NULL AND type IN ('booking_new', 'booking_cancelled', 'booking_moved');

-- 072 dagi trigger; o'zgarish faqat bitta: mutaxassisga ketgan yozuvda data.to = 'staff'
-- (mijozga ham shu turdagi xabar boradi — Telegram nusxasi faqat xodimniki uchun)
CREATE OR REPLACE FUNCTION app.notify_booking() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_type  TEXT;
    v_title TEXT;
    v_when  TEXT;
    v_name  TEXT;
    v_user  BIGINT;
    v_owner BIGINT;
    v_biz   TEXT;
    v_data  JSONB;
BEGIN
    v_data := jsonb_build_object('appointment_id', NEW.id);
    IF TG_OP = 'INSERT' THEN
        IF NEW.source <> 'app' THEN RETURN NEW; END IF;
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
    SELECT c.full_name, c.user_id INTO v_name, v_user FROM business_clients c WHERE c.id = NEW.client_id;
    SELECT m.user_id INTO v_owner FROM business_members m WHERE m.id = NEW.member_id;

    IF v_owner IS DISTINCT FROM app.uid() THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_owner, NEW.business_id, v_type, v_title, v_name || ', ' || v_when,
                v_data || jsonb_build_object('to', 'staff'));
    END IF;
    IF v_user IS NOT NULL AND v_user IS DISTINCT FROM app.uid() AND TG_OP = 'UPDATE' THEN
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (v_user, NEW.business_id, v_type, v_title, v_biz || ', ' || v_when,
                jsonb_build_object('appointment_id', NEW.id));
    END IF;
    RETURN NEW;
END $$;

-- Navbatdagi bitta xodim xabarini egallaydi (Telegram'dan OLDIN, alohida tranzaksiyada): worker yiqilsa ham
-- ikki marta ketmaydi. Telegram ulanmagan bo'lsa ham belgilanadi (keyin ulansa eski xabar yuborilmaydi).
-- 1 soatdan eski xabar yuborilmaydi (server uzoq o'chib qolgan bo'lsa — eskirgan ma'lumot).
CREATE FUNCTION app.claim_staff_telegram()
RETURNS TABLE (id BIGINT, chat_id BIGINT, type TEXT, title TEXT, body TEXT, business_name TEXT)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT n.id FROM notifications n
         WHERE n.tg_sent_at IS NULL AND n.type IN ('booking_new', 'booking_cancelled', 'booking_moved')
           AND n.data ->> 'to' = 'staff' AND n.created_at > now() - interval '1 hour'
         ORDER BY n.created_at
         LIMIT 1
           FOR UPDATE SKIP LOCKED
    ), claimed AS (
        UPDATE notifications n SET tg_sent_at = now() FROM due WHERE n.id = due.id
        RETURNING n.id, n.user_id, n.business_id, n.type, n.title, n.body
    )
    SELECT c.id,
           (SELECT i.chat_id FROM user_identities i WHERE i.user_id = c.user_id AND i.provider = 'telegram'),
           c.type::text, c.title::text, c.body,
           (SELECT b.name FROM businesses b WHERE b.id = c.business_id)
      FROM claimed c
$$;
REVOKE ALL ON FUNCTION app.claim_staff_telegram() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.claim_staff_telegram() TO app_worker;

-- Ilgari yozilgan xabarlar Telegram'ga qayta ketmasin
UPDATE notifications SET tg_sent_at = created_at WHERE tg_sent_at IS NULL;


-- ─── 2) Darhol uyg'otish ────────────────────────────────────────────────────────────────────────
-- Worker LISTEN chronix_notify qiladi; tranzaksiya tugagach signal keladi (bir statement — bitta signal).
CREATE FUNCTION app.signal_notifications() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify('chronix_notify', '');
    RETURN NULL;
END $$;
CREATE TRIGGER signal_notifications AFTER INSERT ON notifications
    FOR EACH STATEMENT EXECUTE FUNCTION app.signal_notifications();
REVOKE ALL ON FUNCTION app.signal_notifications() FROM PUBLIC;


-- ─── 3) Xodim o'z Telegram'ini ulaydi ──────────────────────────────────────────────────────────
-- telegram_logins dagi yozuv: link_user_id bor bo'lsa — bu kirish emas, tizimga kirgan foydalanuvchiga ulash.
ALTER TABLE telegram_logins ADD COLUMN link_user_id BIGINT REFERENCES users(id) ON DELETE CASCADE;

-- Faqat tizimga kirgan foydalanuvchi o'zi uchun ochadi (app.uid()). Nonce'ning o'zi saqlanmaydi (SHA-256).
CREATE FUNCTION app.telegram_link_start(p_nonce_hash TEXT, p_ttl INTEGER) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF app.uid() IS NULL THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    IF (SELECT count(*) FROM telegram_logins
         WHERE link_user_id = app.uid() AND created_at > now() - interval '10 minutes') >= 10 THEN
        RAISE EXCEPTION 'telegram_rate_limited' USING ERRCODE = 'P0429';
    END IF;
    INSERT INTO telegram_logins (nonce_hash, link_user_id, expires_at)
    VALUES (p_nonce_hash, app.uid(), now() + make_interval(secs => p_ttl));
END $$;
REVOKE ALL ON FUNCTION app.telegram_link_start(TEXT, INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.telegram_link_start(TEXT, INTEGER) TO app_api;

-- Bot /start <nonce> oldi. Natija: 'linked' | 'expired' | NULL (bu ulash so'rovi emas — oddiy kirish).
-- Telegram hisobi bitta Chronix foydalanuvchisiga: boshqasiga ulangan bo'lsa ko'chadi (kirishdagi qoida bilan bir xil).
CREATE FUNCTION app.telegram_link_finish(p_nonce_hash TEXT, p_tg_user BIGINT, p_chat BIGINT) RETURNS TEXT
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
    -- 'used' uchun telefon shart (046 CHECK): bog'langan foydalanuvchining raqami yoziladi
    UPDATE telegram_logins
       SET status = 'used', tg_user_id = p_tg_user, tg_chat_id = p_chat,
           phone = (SELECT u.phone FROM users u WHERE u.id = r.link_user_id)
     WHERE id = r.id;
    DELETE FROM user_identities
     WHERE provider = 'telegram' AND (user_id = r.link_user_id OR subject = p_tg_user::text);
    INSERT INTO user_identities (user_id, provider, subject, chat_id)
    VALUES (r.link_user_id, 'telegram', p_tg_user::text, p_chat);
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, r.link_user_id, 'telegram_linked', 'user', r.link_user_id, NULL);
    RETURN 'linked';
END $$;
REVOKE ALL ON FUNCTION app.telegram_link_finish(TEXT, BIGINT, BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.telegram_link_finish(TEXT, BIGINT, BIGINT) TO app_auth;

-- Ilova/panel: "Telegram ulangan" belgisi (user_identities app_api'ga yopiq)
CREATE FUNCTION app.my_telegram_linked() RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT EXISTS (SELECT 1 FROM user_identities
                    WHERE user_id = app.uid() AND provider = 'telegram' AND chat_id IS NOT NULL)
$$;
REVOKE ALL ON FUNCTION app.my_telegram_linked() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.my_telegram_linked() TO app_api;
