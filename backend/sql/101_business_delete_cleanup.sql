-- Muassasa o'chirilganda bazada qoldiq qolmasin (egasi qarori 2026-12-16).
--  * Asosiy ma'lumotlar FK ON DELETE CASCADE bilan o'chadi (46 jadval). FK'siz ikki jurnal qolib ketardi:
--    trial_events (nom + direktor telefoni nusxasi) va superadmin_bot_notices — endi ular ham tozalanadi.
--    Muassasa haqida faqat bitta audit yozuvi qoladi: kim, qachon, qaysi nomdagi muassasani o'chirdi.
--  * Super Admin o'chirganda: direktor/xodim hisobi boshqa muassasada faol a'zo bo'lmasa va hech qayerda
--    mijoz bo'lmasa — faolsizlik qoidasidagidek tozalanadi (app.purge_user). Super Admin hech qachon.
--  * Sinov muddati tugab avtomatik o'chirish (trial_delete) ham shu yagona yo'ldan o'tadi; u yerda direktor
--    hisobi qoladi (qayta ro'yxatdan o'tishi mumkin — worker xabari shuni aytadi).
--  * Arizani rad etish (signup_reject) ham shu yo'ldan, direktor hisobi qoladi.
--  * purge_user parol nusxalarini (owner_password_enc, issued_password_enc) ham o'chiradi.

CREATE OR REPLACE FUNCTION app.delete_business_core(p_id BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    UPDATE businesses SET parent_id = NULL WHERE parent_id = p_id;
    DELETE FROM trial_events           WHERE business_id = p_id;
    -- Yuborilgan va hali ochiq bot xabari qoladi: worker uni natija bilan tahrirlaydi, keyin o'zi o'chiradi
    DELETE FROM superadmin_bot_notices WHERE business_id = p_id AND (sent_at IS NULL OR closed_at IS NOT NULL);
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


-- Super Admin: muassasa + boshqa joyda kerak bo'lmagan direktor/xodim hisoblari
CREATE OR REPLACE FUNCTION app.delete_business(p_id BIGINT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_users BIGINT[];
    v_uid   BIGINT;
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT array_agg(DISTINCT m.user_id) INTO v_users FROM business_members m WHERE m.business_id = p_id;
    IF NOT app.delete_business_core(p_id) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    FOREACH v_uid IN ARRAY coalesce(v_users, '{}') LOOP
        IF v_uid IS DISTINCT FROM app.uid()
           AND NOT EXISTS (SELECT 1 FROM business_members m WHERE m.user_id = v_uid AND m.is_active)
           AND NOT EXISTS (SELECT 1 FROM business_clients c WHERE c.user_id = v_uid) THEN
            PERFORM app.purge_user(v_uid, 'business_deleted');
        END IF;
    END LOOP;
END $$;


CREATE OR REPLACE FUNCTION app.trial_delete(p_business BIGINT, p_details JSONB) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_name TEXT;
    v_slug TEXT;
BEGIN
    SELECT b.name, b.slug INTO v_name, v_slug
      FROM business_signups s JOIN businesses b ON b.id = s.business_id
     WHERE s.business_id = p_business AND s.status = 'trial' AND b.signup_source = 'self'
       AND s.trial_ends_at <= now()
       AND NOT EXISTS (SELECT 1 FROM businesses ch WHERE ch.parent_id = b.id);
    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;
    PERFORM app.delete_business_core(p_business);
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, NULL, 'delete', 'business', p_business,
            jsonb_build_object('name', v_name, 'slug', v_slug, 'reason', 'trial_expired') || coalesce(p_details, '{}'));
    RETURN TRUE;
END $$;


-- Arizani rad etish: muassasa va jurnallari o'chadi, direktor hisobi qoladi (qayta ariza berishi mumkin, xabar boradi)
CREATE OR REPLACE FUNCTION app.signup_reject(p_business BIGINT, p_reason TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_name TEXT;
    v_slug TEXT;
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT b.name, b.slug INTO v_name, v_slug
      FROM business_signups s JOIN businesses b ON b.id = s.business_id
     WHERE s.business_id = p_business AND s.status = 'pending';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'signup_not_pending' USING ERRCODE = 'P0466';
    END IF;
    PERFORM app.delete_business_core(p_business);
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, app.uid(), 'delete', 'business', p_business,
            jsonb_build_object('name', v_name, 'slug', v_slug, 'reason', 'rejected',
                               'note', left(coalesce(p_reason, ''), 500)));
END $$;


CREATE OR REPLACE FUNCTION app.purge_user(p_uid BIGINT, p_reason TEXT) RETURNS BOOLEAN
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
           owner_password_enc = NULL, issued_password_enc = NULL,
           token_version = token_version + 1, inactivity_warned_at = NULL
     WHERE id = p_uid;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (NULL, NULL, 'purge', 'user', p_uid, jsonb_build_object('reason', p_reason));
    RETURN TRUE;
END $$;


CREATE OR REPLACE FUNCTION app.superadmin_bot_closed()
RETURNS TABLE (chat_id BIGINT, message_id BIGINT, body TEXT, outcome TEXT, reason TEXT)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    -- Muassasasi o'chgan va oldingi chaqiruvda yopilgan xabarlar endi kerak emas (qoldiq qolmasin)
    DELETE FROM superadmin_bot_notices n
     WHERE n.closed_at IS NOT NULL AND NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = n.business_id);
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
        -- Ariza rad etilib muassasa o'chgan: jurnal tozalangan, natija audit yozuvidan (sql/101)
        (SELECT 'rejected', nullif(l.changes ->> 'note', '') FROM audit_logs l
          WHERE n.kind = 'signup' AND l.action = 'delete' AND l.entity_type = 'business' AND l.entity_id = n.ref_id
            AND l.changes ->> 'reason' = 'rejected'
            AND NOT EXISTS (SELECT 1 FROM trial_events e WHERE e.business_id = n.ref_id AND e.event IN ('approved', 'rejected'))
          ORDER BY l.id DESC LIMIT 1)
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


-- Bir martalik: avval o'chirilgan muassasalardan qolgan jurnal yozuvlari
DELETE FROM trial_events t WHERE NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = t.business_id);
DELETE FROM superadmin_bot_notices n WHERE (n.sent_at IS NULL OR n.closed_at IS NOT NULL)
   AND NOT EXISTS (SELECT 1 FROM businesses b WHERE b.id = n.business_id);
