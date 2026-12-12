-- 085: bo'sh vaqtga tezkor bron — kassir va xodimlar (TZ 2026-12-12).
-- 1. Qabulxona bor muassasada ham xodim O'ZIGA bron qo'sha oladi (avval 042 buni yopardi). Yopiq qoladi: boshqaga
--    bron (appointments.manage) va to'lov (payments.accept, payments.accept_own) — ularni qabulxona qiladi.
--    Direktor alohida xodimdan "appointments.manage_own" huquqini olib qo'ysa, u avvalgidek bron qila olmaydi.
-- 2. "Tezkor qabul" (hozirdan): xodim ham — faqat o'ziga.
-- 3. "Ish vaqtida" endi kunlik smenani (staff_days: dam olish, alohida soat) hisobga oladi va xizmat smena ichida
--    TUGASHI kerak. Ish vaqtidan tashqari — faqat qabulxona ataylab tasdiqlasa (p_outside), xodimga mumkin emas.
-- 4. Telefonsiz mijoz: ko'chadan kelgan odam telefonini aytmasligi mumkin (business_clients.phone NULL).

CREATE OR REPLACE FUNCTION app.reception_locked(p_role member_role, p_business BIGINT, p_perm TEXT) RETURNS BOOLEAN
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT p_role = 'staff'
       AND p_perm IN ('appointments.manage', 'payments.accept', 'payments.accept_own')
       AND app.has_reception(p_business)
$$;

ALTER TABLE business_clients ALTER COLUMN phone DROP NOT NULL;

-- Berilgan oraliq to'liq ish vaqti ichidami: kunlik reja -> haftalik jadval -> muassasa soatlari (slots_core bilan bir xil)
CREATE FUNCTION app.in_shift(p_member BIGINT, p_start TIMESTAMPTZ, p_end TIMESTAMPTZ) RETURNS BOOLEAN
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_business BIGINT;
    v_tz       TEXT;
    v_day      DATE;
    v_plan     RECORD;
BEGIN
    SELECT m.business_id, b.timezone INTO v_business, v_tz
      FROM business_members m JOIN businesses b ON b.id = m.business_id WHERE m.id = p_member;
    v_day := (p_start AT TIME ZONE v_tz)::date;
    SELECT * INTO v_plan FROM staff_days sd WHERE sd.member_id = p_member AND sd.day = v_day;
    IF v_plan.kind IS NOT NULL AND v_plan.kind <> 'work' THEN
        RETURN FALSE;
    END IF;
    RETURN EXISTS (
        SELECT 1
          FROM (SELECT v_plan.start_time AS s, v_plan.end_time AS e WHERE v_plan.start_time IS NOT NULL
                UNION ALL
                SELECT ss.start_time, ss.end_time FROM staff_schedules ss
                 WHERE v_plan.start_time IS NULL
                   AND ss.member_id = p_member AND ss.weekday = extract(isodow FROM v_day)
                UNION ALL
                SELECT bh.opens_at, bh.closes_at FROM business_hours bh
                 WHERE v_plan.start_time IS NULL
                   AND bh.business_id = v_business AND bh.weekday = extract(isodow FROM v_day)
                   AND NOT EXISTS (SELECT 1 FROM staff_schedules ss WHERE ss.member_id = p_member)) w
         WHERE (v_day + w.s) AT TIME ZONE v_tz <= p_start AND p_end <= (v_day + w.e) AT TIME ZONE v_tz);
END $$;
REVOKE ALL ON FUNCTION app.in_shift(BIGINT, TIMESTAMPTZ, TIMESTAMPTZ) FROM PUBLIC;

-- Qabulxona — hamma mutaxassislar; xodim — faqat o'zi
CREATE OR REPLACE FUNCTION app.walk_in_options(p_business BIGINT, p_service BIGINT)
RETURNS TABLE (member_id BIGINT, full_name TEXT, title TEXT, price BIGINT, duration_min INTEGER, free BOOLEAN,
               busy_until TIMESTAMPTZ, on_shift BOOLEAN)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
DECLARE
    v_now TIMESTAMPTZ := date_trunc('minute', now());
    v_all BOOLEAN := app.has_perm(p_business, 'appointments.manage');
    v_me  BIGINT  := app.my_member_in(p_business);
BEGIN
    IF NOT v_all AND NOT app.can_book_for(p_business, v_me) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;

    RETURN QUERY
    SELECT m.id, u.full_name::text, m.title::text, coalesce(ms.custom_price, s.price), d.mins,
           busy.until IS NULL, busy.until,
           app.in_shift(m.id, v_now, v_now + make_interval(mins => d.mins))
      FROM business_members m
      JOIN users u            ON u.id = m.user_id AND u.status = 'active'
      JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
      JOIN services s         ON s.id = ms.service_id AND s.is_active
     CROSS JOIN LATERAL (SELECT coalesce(ms.custom_duration, s.duration_min) AS mins) d
      LEFT JOIN LATERAL (
            SELECT max(x.b_end) AS until
              FROM (SELECT a.starts_at AS b_start, a.ends_at AS b_end FROM appointments a
                     WHERE a.member_id = m.id AND a.status IN ('pending', 'confirmed', 'in_progress')
                    UNION ALL
                    SELECT t.starts_at, t.ends_at FROM staff_time_off t WHERE t.member_id = m.id) x
             WHERE tstzrange(x.b_start, x.b_end) && tstzrange(v_now, v_now + make_interval(mins => d.mins))
           ) busy ON TRUE
     WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
       AND (v_all OR m.id = v_me)
     ORDER BY (busy.until IS NULL) DESC, 8 DESC, u.full_name;
END $$;

DROP FUNCTION app.walk_in_book(BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT);
CREATE FUNCTION app.walk_in_book(p_business BIGINT, p_member BIGINT, p_service BIGINT, p_client_name TEXT,
                                 p_client_phone TEXT, p_note TEXT DEFAULT NULL, p_outside BOOLEAN DEFAULT FALSE)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_uid     BIGINT := app.uid();
    v_now     TIMESTAMPTZ := date_trunc('minute', now());
    v_tz      TEXT;
    v_day     DATE;
    v_name    TEXT;
    v_client  BIGINT;
    v_id      BIGINT;
    v_outside BOOLEAN;
    v         RECORD;
BEGIN
    IF NOT app.can_book_for(p_business, p_member) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT s.name INTO v_name FROM services s WHERE s.id = p_service AND s.business_id = p_business AND s.is_active;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    SELECT b.timezone INTO v_tz FROM businesses b WHERE b.id = p_business;
    v_day := (v_now AT TIME ZONE v_tz)::date;
    v_outside := p_outside AND p_member IS NOT NULL AND app.has_perm(p_business, 'appointments.manage');

    IF p_member IS NOT NULL AND NOT v_outside AND EXISTS (
        SELECT 1 FROM app.walk_in_options(p_business, p_service) o
         WHERE o.member_id = p_member AND o.free AND NOT o.on_shift) THEN
        RAISE EXCEPTION 'outside_hours' USING ERRCODE = 'P0471';
    END IF;

    INSERT INTO business_clients (business_id, full_name, phone)
    VALUES (p_business, p_client_name, p_client_phone)
    ON CONFLICT (business_id, phone) DO UPDATE SET full_name = business_clients.full_name
    RETURNING id INTO v_client;

    FOR v IN
        SELECT o.member_id, o.price, o.duration_min
          FROM app.walk_in_options(p_business, p_service) o
         WHERE o.free AND (o.on_shift OR v_outside) AND (p_member IS NULL OR o.member_id = p_member)
         ORDER BY (SELECT count(*) FROM appointments a
                    WHERE a.member_id = o.member_id AND a.status <> 'cancelled'
                      AND a.starts_at >= v_day::timestamp AT TIME ZONE v_tz
                      AND a.starts_at <  (v_day + 1)::timestamp AT TIME ZONE v_tz), o.member_id
    LOOP
        BEGIN
            INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status, source,
                                      total_price, client_note, created_by, checked_in_at)
            VALUES (p_business, v_client, v.member_id, v_now, v_now + make_interval(mins => v.duration_min),
                    'in_progress', 'walk_in', v.price, p_note, v_uid, now())
            RETURNING id INTO v_id;
        -- Bir ustaga bir paytda ikki so'rov (usta o'zi va qabulxona): deadlock ham "band" degani (079 bilan bir xil)
        EXCEPTION WHEN exclusion_violation OR deadlock_detected THEN
            CONTINUE;
        END;
        INSERT INTO appointment_services (business_id, appointment_id, service_id, service_name, price, duration_min,
                                          added_by)
        VALUES (p_business, v_id, p_service, v_name, v.price, v.duration_min, v_uid);
        INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
        VALUES (p_business, v_uid, 'create', 'appointment', v_id,
                jsonb_build_object('member_id', v.member_id, 'service_id', p_service, 'walk_in', TRUE,
                                   'any_staff', p_member IS NULL, 'outside_hours', v_outside));
        RETURN v_id;
    END LOOP;

    RAISE EXCEPTION 'nobody_free' USING ERRCODE = 'P0423';
END $$;
REVOKE ALL ON FUNCTION app.walk_in_book(BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT, BOOLEAN) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.walk_in_book(BIGINT, BIGINT, BIGINT, TEXT, TEXT, TEXT, BOOLEAN) TO app_api;

-- Telefonsiz mijozga SMS/eslatma navbatga olinmaydi (qolgan qismi o'zgarmagan)
CREATE OR REPLACE FUNCTION app.next_due_reminder(p_lead_min integer)
 RETURNS TABLE(appointment_id bigint, phone text, business_name text, slot_time text)
 LANGUAGE sql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
    SELECT a.id, c.phone::text, b.name::text, to_char(a.starts_at AT TIME ZONE b.timezone, 'HH24:MI')
      FROM appointments a
      JOIN business_clients c ON c.id = a.client_id
      JOIN businesses b       ON b.id = a.business_id AND b.status = 'active'
                             AND app.subscription_ok(b.is_active, b.subscription_ends_at)
     WHERE a.status IN ('pending', 'confirmed')
       AND (c.phone IS NOT NULL OR c.user_id IS NOT NULL)              -- telefonsiz mijozga eslatma yuborib bo'lmaydi
       AND a.starts_at > now()
       AND a.starts_at <= now() + make_interval(mins => p_lead_min)
       AND a.created_at < a.starts_at - make_interval(mins => p_lead_min)
       AND NOT EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = a.id)
     ORDER BY a.starts_at
     LIMIT 1
       FOR UPDATE OF a SKIP LOCKED
$function$;

CREATE OR REPLACE FUNCTION app.auto_messages_scan(p_business bigint DEFAULT NULL::bigint, p_now timestamp with time zone DEFAULT now(), p_sms boolean DEFAULT false)
 RETURNS TABLE(chat_id bigint, phone text, title text, body text)
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    r       RECORD;
    v_text  RECORD;
    v_type  TEXT;
    v_data  JSONB;
    v_chat  BIGINT;
BEGIN
    FOR r IN
        -- Tug'ilgan kun: bugun (muassasa vaqti), kunduzi. Ilovasi bor mijoz — ilovaga; yo'q — SMS (yoqilgan bo'lsa)
        SELECT 'birthday'::text AS kind, c.business_id, c.id AS client_id, c.user_id, c.phone, b.name AS business_name,
               b.slug, extract(year FROM p_now AT TIME ZONE b.timezone)::text AS ref, s.birthday_text AS custom,
               NULL::bigint AS appointment_id
          FROM auto_message_settings s
          JOIN businesses b       ON b.id = s.business_id AND b.is_active
          JOIN business_clients c ON c.business_id = s.business_id
          LEFT JOIN users u       ON u.id = c.user_id
         WHERE s.birthday_enabled AND (p_business IS NULL OR s.business_id = p_business)
           AND (u.status = 'active' OR (c.user_id IS NULL AND c.phone IS NOT NULL AND p_sms AND s.sms_enabled))
           AND extract(hour FROM p_now AT TIME ZONE b.timezone) BETWEEN 10 AND 19
           AND coalesce(c.birth_date, u.birth_date) IS NOT NULL
           AND (to_char(coalesce(c.birth_date, u.birth_date), 'MM-DD') = to_char(p_now AT TIME ZONE b.timezone, 'MM-DD')
                -- 29-fevralda tug'ilganlar kabisa bo'lmagan yilda 28-fevralda tabriklanadi
                OR (to_char(coalesce(c.birth_date, u.birth_date), 'MM-DD') = '02-29'
                    AND to_char(p_now AT TIME ZONE b.timezone, 'MM-DD') = '02-28'
                    AND to_char((p_now AT TIME ZONE b.timezone)::date + 1, 'MM-DD') = '03-01'))
        UNION ALL
        -- Sharh so'rash: faqat ilovasi bor mijozga (baholash ilovada), yakunlangan tashrifdan N soat o'tib
        SELECT 'review', a.business_id, a.client_id, c.user_id, c.phone, b.name, b.slug, a.id::text, NULL, a.id
          FROM auto_message_settings s
          JOIN businesses b       ON b.id = s.business_id AND b.is_active
          JOIN appointments a     ON a.business_id = s.business_id AND a.status = 'completed'
          JOIN business_clients c ON c.id = a.client_id AND c.user_id IS NOT NULL
         WHERE s.review_enabled AND s.review_delay_hours > 0 AND (p_business IS NULL OR s.business_id = p_business)
           AND a.ends_at + make_interval(hours => s.review_delay_hours) <= p_now
           AND a.ends_at + make_interval(hours => s.review_delay_hours) > p_now - INTERVAL '2 days'
           AND NOT EXISTS (SELECT 1 FROM reviews v WHERE v.appointment_id = a.id)
           AND NOT EXISTS (SELECT 1 FROM notifications n WHERE n.user_id = c.user_id AND n.type = 'review_request'
                             AND (n.data ->> 'appointment_id')::bigint = a.id)
        UNION ALL
        -- Qaytarish: oxirgi tashrifdan N kun o'tgan, kelgusi/ochiq broni yo'q; shu tashrif uchun bir marta
        SELECT 'winback', c.business_id, c.id, c.user_id, c.phone, b.name, b.slug,
               (lv.last_at AT TIME ZONE b.timezone)::date::text, s.winback_text, NULL
          FROM auto_message_settings s
          JOIN businesses b       ON b.id = s.business_id AND b.is_active
          JOIN business_clients c ON c.business_id = s.business_id
          LEFT JOIN users u       ON u.id = c.user_id
          CROSS JOIN LATERAL (SELECT max(a.starts_at) AS last_at FROM appointments a
                               WHERE a.client_id = c.id AND a.status = 'completed') lv
         WHERE s.winback_enabled AND (p_business IS NULL OR s.business_id = p_business)
           AND (u.status = 'active' OR (c.user_id IS NULL AND c.phone IS NOT NULL AND p_sms AND s.sms_enabled))
           AND extract(hour FROM p_now AT TIME ZONE b.timezone) BETWEEN 10 AND 19
           AND lv.last_at IS NOT NULL
           AND lv.last_at < p_now - make_interval(days => s.winback_days)
           AND lv.last_at > p_now - make_interval(days => s.winback_days + 30)    -- juda eskilarni bezovta qilmaymiz
           AND NOT EXISTS (SELECT 1 FROM appointments f WHERE f.client_id = c.id
                             AND f.status IN ('pending', 'confirmed', 'in_progress') AND f.starts_at > lv.last_at)
        LIMIT 500
    LOOP
        -- Navbatdagi tekshiruvlar bilan poyga bo'lsa ham bir marta: avval jurnalga yozamiz
        INSERT INTO auto_messages_sent (business_id, client_id, kind, ref_key, sms)
        VALUES (r.business_id, r.client_id, r.kind, r.ref, r.user_id IS NULL)
        ON CONFLICT DO NOTHING;
        IF NOT FOUND THEN
            CONTINUE;
        END IF;

        v_text := app.auto_message_text(r.kind, r.business_name, r.custom);

        IF r.user_id IS NULL THEN                         -- ilovasiz mijoz: faqat SMS
            chat_id := NULL;
            phone   := r.phone;
            title   := v_text.title;
            body    := v_text.body;
            RETURN NEXT;
            CONTINUE;
        END IF;

        v_data := jsonb_build_object('business_id', r.business_id, 'slug', r.slug);
        v_type := CASE r.kind WHEN 'birthday' THEN 'promo_birthday' WHEN 'review' THEN 'review_request'
                              ELSE 'promo_winback' END;
        IF r.kind = 'review' THEN
            v_data := jsonb_build_object('appointment_id', r.appointment_id, 'action', 'review');
        END IF;
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        VALUES (r.user_id, r.business_id, v_type, v_text.title, v_text.body, v_data);

        SELECT i.chat_id INTO v_chat FROM user_identities i
         WHERE i.user_id = r.user_id AND i.provider = 'telegram' AND i.chat_id IS NOT NULL LIMIT 1;
        IF v_chat IS NOT NULL THEN
            UPDATE auto_messages_sent SET telegram = true
             WHERE business_id = r.business_id AND client_id = r.client_id AND kind = r.kind AND ref_key = r.ref;
            chat_id := v_chat;
            phone   := NULL;
            title   := v_text.title;
            body    := v_text.body;
            RETURN NEXT;
        END IF;
    END LOOP;
END $function$;
