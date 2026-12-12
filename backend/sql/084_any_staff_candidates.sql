-- 084: "istalgan usta" — goho noto'g'ri "Usta yoki xizmat topilmadi" (2026-12-12).
-- slots_core xizmatni qilmaydigan ustaga chaqirilsa "not_found" beradi. U nomzodlar saralanadigan so'rovning o'zida
-- turgani uchun PostgreSQL (statistikaga qarab) goho uni saralashdan OLDIN, hamma ustaga chaqirardi: bron va bo'sh
-- vaqtlar 404 bo'lar, kutish ro'yxatida esa xato yutilib, mijozga taklif bormasdi.
-- Endi avval mos ustalar ajratiladi (MATERIALIZED — rejalovchi tartibni o'zgartira olmaydi), vaqt faqat ularga.
-- Yana: xizmatni qiladigan faol usta umuman bo'lmasa — "vaqt band" emas, "topilmadi".
-- Huquqlar (GRANT) CREATE OR REPLACE da saqlanadi.

CREATE OR REPLACE FUNCTION app.reception_book(p_business bigint, p_member bigint, p_service bigint, p_starts_at timestamp with time zone, p_client_name text, p_client_phone text, p_note text DEFAULT NULL::text)
 RETURNS bigint
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v_uid    BIGINT := app.uid();
    v_tz     TEXT;
    v_day    DATE;
    v_client BIGINT;
    v_id     BIGINT;
    v        RECORD;
BEGIN
    -- Qabulxona/direktor — istalgan mutaxassisga; qabulxonasiz muassasada oddiy xodim — faqat o'ziga
    IF NOT app.can_book_for(p_business, p_member) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM services s WHERE s.id = p_service AND s.business_id = p_business AND s.is_active)
       OR (p_member IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM member_services ms
             WHERE ms.member_id = p_member AND ms.service_id = p_service AND ms.business_id = p_business)) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;

    -- Bu xizmatni qiladigan faol usta umuman yo'q — "vaqt band" emas, "topilmadi"
    IF NOT EXISTS (
        SELECT 1 FROM business_members m
          JOIN users u            ON u.id = m.user_id AND u.status = 'active'
          JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
         WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
           AND (p_member IS NULL OR m.id = p_member)) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;

    SELECT b.timezone INTO v_tz FROM businesses b WHERE b.id = p_business;
    v_day := (p_starts_at AT TIME ZONE v_tz)::date;

    -- Mavjud mijozning ismi o'zgarmaydi: bir raqam ostida boshqa odam nomi yozilib ketmasin
    INSERT INTO business_clients (business_id, full_name, phone)
    VALUES (p_business, p_client_name, p_client_phone)
    ON CONFLICT (business_id, phone) DO UPDATE SET full_name = business_clients.full_name
    RETURNING id INTO v_client;

    FOR v IN
        WITH masters AS MATERIALIZED (
            SELECT m.id AS member_id, coalesce(ms.custom_price, s.price) AS price, s.name
              FROM business_members m
              JOIN users u            ON u.id = m.user_id AND u.status = 'active'
              JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
              JOIN services s         ON s.id = ms.service_id AND s.is_active
             WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
               AND (p_member IS NULL OR m.id = p_member)
        )
        SELECT k.member_id, k.price, k.name, c.slot_end
          FROM masters k
         CROSS JOIN LATERAL app.compute_slots(k.member_id, p_service, v_day, 5, NULL) c
         WHERE c.slot_start = p_starts_at
         ORDER BY (SELECT count(*) FROM appointments a
                    WHERE a.member_id = k.member_id AND a.status IN ('pending', 'confirmed', 'in_progress')
                      AND a.starts_at >= v_day::timestamp AT TIME ZONE v_tz
                      AND a.starts_at <  (v_day + 1)::timestamp AT TIME ZONE v_tz), k.member_id
    LOOP
        BEGIN
            INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status, source,
                                      total_price, client_note, created_by)
            VALUES (p_business, v_client, v.member_id, p_starts_at, v.slot_end, 'confirmed', 'admin',
                    v.price, p_note, v_uid)
            RETURNING id INTO v_id;
        -- Bir ustaga bir vaqtda ikki so'rov: exclusion tekshiruvi ikkalasini bir-birini kutdirib qo'yadi
        -- (PostgreSQL buni deadlock deb bittasini to'xtatadi). Bu ham "usta band" — keyingi ustaga o'tamiz,
        -- hech kim qolmasa pastda 23P01 (409 "Bu vaqt band"); avval foydalanuvchi 500 ko'rardi.
        EXCEPTION WHEN exclusion_violation OR deadlock_detected THEN
            CONTINUE;
        END;

        INSERT INTO appointment_services (business_id, appointment_id, service_id, service_name, price, duration_min)
        VALUES (p_business, v_id, p_service, v.name, v.price,
                extract(epoch FROM v.slot_end - p_starts_at)::int / 60);

        INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
        VALUES (p_business, v_uid, 'create', 'appointment', v_id,
                jsonb_build_object('member_id', v.member_id, 'service_id', p_service, 'starts_at', p_starts_at,
                                   'any_staff', p_member IS NULL));
        RETURN v_id;
    END LOOP;

    RAISE EXCEPTION 'slot_not_available' USING ERRCODE = '23P01';
END $function$;

CREATE OR REPLACE FUNCTION app.any_staff_slots(p_business bigint, p_service bigint, p_day date, p_step integer DEFAULT 30)
 RETURNS TABLE(slot_start timestamp with time zone, slot_end timestamp with time zone, slot_time text, free_staff integer)
 LANGUAGE plpgsql
 STABLE SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
BEGIN
    IF NOT app.has_perm(p_business, 'appointments.manage') THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    RETURN QUERY
    WITH masters AS MATERIALIZED (
        SELECT m.id AS member_id
          FROM business_members m
          JOIN users u            ON u.id = m.user_id AND u.status = 'active'
          JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
          JOIN services s         ON s.id = ms.service_id AND s.is_active
         WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
    )
    SELECT c.slot_start, min(c.slot_end), c.slot_time, count(*)::int
      FROM masters k
     CROSS JOIN LATERAL app.compute_slots(k.member_id, p_service, p_day, p_step, NULL) c
     GROUP BY c.slot_start, c.slot_time
     ORDER BY c.slot_start;
END $function$;

CREATE OR REPLACE FUNCTION app.waitlist_scan(p_business bigint DEFAULT NULL::bigint)
 RETURNS integer
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    e       RECORD;
    v_today DATE;
    v_m     BIGINT;
    v_start TIMESTAMPTZ;
    v_new   INTEGER := 0;
BEGIN
    -- Muddati o'tganlar
    UPDATE waitlist_entries w SET status = 'expired'
      FROM businesses b
     WHERE b.id = w.business_id AND w.status IN ('waiting', 'offered')
       AND w.date_to < (now() AT TIME ZONE b.timezone)::date
       AND (p_business IS NULL OR w.business_id = p_business);

    -- Mijoz shu xizmatga o'zi (ilovadan yoki qabulxona orqali) bron qilgan bo'lsa — navbatdan chiqadi
    UPDATE waitlist_entries w SET status = 'booked', appointment_id = x.id
      FROM (SELECT DISTINCT ON (w2.id) w2.id AS entry_id, a.id
              FROM waitlist_entries w2
              JOIN businesses b ON b.id = w2.business_id
              JOIN appointments a ON a.client_id = w2.client_id AND a.created_at >= w2.created_at
                                 AND a.status IN ('pending', 'confirmed', 'in_progress', 'completed')
              JOIN appointment_services s ON s.appointment_id = a.id AND s.service_id = w2.service_id
             WHERE w2.status IN ('waiting', 'offered')
               AND (a.starts_at AT TIME ZONE b.timezone)::date BETWEEN w2.date_from AND w2.date_to
               AND (p_business IS NULL OR w2.business_id = p_business)
             ORDER BY w2.id, a.starts_at) x
     WHERE w.id = x.entry_id;

    -- Navbat tartibida: avval yozilgan — avval taklif oladi
    FOR e IN
        SELECT w.*, b.timezone, b.name AS business_name, b.slug, c.user_id
          FROM waitlist_entries w
          JOIN businesses b       ON b.id = w.business_id
          JOIN business_clients c ON c.id = w.client_id
         WHERE w.status IN ('waiting', 'offered') AND (p_business IS NULL OR w.business_id = p_business)
         ORDER BY w.business_id, w.created_at, w.id
           FOR UPDATE OF w SKIP LOCKED
    LOOP
        v_today := (now() AT TIME ZONE e.timezone)::date;

        v_m := NULL;
        v_start := NULL;
        BEGIN
            -- Berilgan taklif hamon bo'sh bo'lsa — o'zgarishsiz (mijozga qayta xabar bormaydi)
            IF e.status = 'offered' AND e.offered_member_id IS NOT NULL AND EXISTS (
                SELECT 1 FROM app.slots_core(e.offered_member_id, e.service_id,
                                             (e.offered_starts_at AT TIME ZONE e.timezone)::date, 5, NULL) c
                 WHERE c.slot_start = e.offered_starts_at AND c.slot_start > now()) THEN
                CONTINUE;
            END IF;

            WITH masters AS MATERIALIZED (
                SELECT m.id AS member_id
                  FROM business_members m
                  JOIN users u            ON u.id = m.user_id AND u.status = 'active'
                  JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = e.service_id
                  JOIN services s         ON s.id = ms.service_id AND s.is_active
                 WHERE m.business_id = e.business_id AND m.is_active AND m.is_bookable
                   AND (e.member_id IS NULL OR m.id = e.member_id)
            )
            SELECT k.member_id, c.slot_start INTO v_m, v_start
              FROM generate_series(greatest(e.date_from, v_today), least(e.date_to, v_today + 60), INTERVAL '1 day') g(d)
             CROSS JOIN masters k
             CROSS JOIN LATERAL app.slots_core(k.member_id, e.service_id, g.d::date, 15, NULL) c
             WHERE c.slot_start > now() + INTERVAL '30 minutes'          -- mijoz yetib kelishga ulgursin
               AND (e.time_from IS NULL
                    OR ((c.slot_start AT TIME ZONE e.timezone)::time >= e.time_from
                        AND (c.slot_start AT TIME ZONE e.timezone)::time < e.time_to))
               -- Bir vaqt — bitta taklif: boshqa yozuvga berilgan vaqt o'tkazib yuboriladi
               AND NOT EXISTS (SELECT 1 FROM waitlist_entries o
                                WHERE o.id <> e.id AND o.status = 'offered'
                                  AND o.offered_member_id = k.member_id AND o.offered_starts_at = c.slot_start)
             ORDER BY c.slot_start, k.member_id
             LIMIT 1;
        EXCEPTION WHEN OTHERS THEN
            v_m := NULL;                                              -- bitta yozuv xatosi butun tekshiruvni to'xtatmasin
        END;

        IF v_m IS NULL THEN
            IF e.status = 'offered' THEN
                UPDATE waitlist_entries SET status = 'waiting' WHERE id = e.id;
            END IF;
            CONTINUE;
        END IF;

        UPDATE waitlist_entries
           SET status = 'offered', offered_member_id = v_m, offered_starts_at = v_start, offered_at = now()
         WHERE id = e.id;
        v_new := v_new + 1;

        IF e.user_id IS NOT NULL THEN
            INSERT INTO notifications (user_id, business_id, type, title, body, data)
            VALUES (e.user_id, e.business_id, 'waitlist_offer', 'Siz kutgan vaqt bo''shadi',
                    e.business_name || ', ' || to_char(v_start AT TIME ZONE e.timezone, 'DD.MM HH24:MI')
                        || '. Tezroq bron qiling — vaqt boshqalarga ham ochiq.',
                    jsonb_build_object('business_id', e.business_id, 'slug', e.slug, 'service_id', e.service_id,
                                       'member_id', v_m, 'starts_at', v_start, 'waitlist_id', e.id));
        END IF;
    END LOOP;
    RETURN v_new;
END $function$;
