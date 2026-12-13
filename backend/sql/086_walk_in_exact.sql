-- 086: "Hozir" bronida bo'shlik aniq hisoblanadi (TZ 2026-12-13).
-- walk_in_options faqat bronning boshlanish/tugashiga qarardi: xizmatdan keyingi bufer (tozalash), kutish oynasi va
-- xona/kreslo hisobga olinmasdi. Natija: ekranda "Bo'sh", bosilganda esa 409; "istalgan usta" ham keyingi ustaga
-- o'tmasdi (bufer to'qnashuvi xizmat qatori yozilganda, ya'ni ushlash blokidan tashqarida chiqardi).
-- Endi qoida slots_core ("Vaqt tanlash") bilan bir xil: xizmat + bufer bo'sh va kerakli xona bor.
-- Yangi ustunlar: busy_from (bandlik qachon boshlanadi — hozir bo'sh, lekin yaqinda broni bor), room_free.

DROP FUNCTION app.walk_in_options(BIGINT, BIGINT);
CREATE FUNCTION app.walk_in_options(p_business BIGINT, p_service BIGINT)
RETURNS TABLE (member_id BIGINT, full_name TEXT, title TEXT, price BIGINT, duration_min INTEGER, free BOOLEAN,
               busy_until TIMESTAMPTZ, on_shift BOOLEAN, busy_from TIMESTAMPTZ, room_free BOOLEAN)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
DECLARE
    v_now  TIMESTAMPTZ := date_trunc('minute', now());
    v_all  BOOLEAN := app.has_perm(p_business, 'appointments.manage');
    v_me   BIGINT  := app.my_member_in(p_business);
    v_need BIGINT[] := '{}';
BEGIN
    IF NOT v_all AND NOT app.can_book_for(p_business, v_me) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF EXISTS (SELECT 1 FROM services s WHERE s.id = p_service AND s.business_id = p_business) THEN
        v_need := app.service_resource_ids(p_service);
    END IF;

    RETURN QUERY
    SELECT m.id, u.full_name::text, m.title::text, coalesce(ms.custom_price, s.price), d.mins,
           busy.until IS NULL AND room.ok, busy.until,
           app.in_shift(m.id, v_now, v_now + make_interval(mins => d.mins)), busy.since, room.ok
      FROM business_members m
      JOIN users u            ON u.id = m.user_id AND u.status = 'active'
      JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
      JOIN services s         ON s.id = ms.service_id AND s.is_active
     CROSS JOIN LATERAL (SELECT coalesce(ms.custom_duration, s.duration_min)::int AS mins) d
     CROSS JOIN LATERAL (SELECT cardinality(v_need) = 0 OR EXISTS (
                SELECT 1 FROM unnest(v_need) rid
                 WHERE app.resource_free(rid, v_now, v_now + make_interval(mins => d.mins), NULL)) AS ok) room
      LEFT JOIN LATERAL (
            SELECT min(x.b_start) AS since, max(x.b_end) AS until
              FROM (SELECT lower(r) AS b_start, upper(r) AS b_end FROM appointments a, unnest(a.busy) r
                     WHERE a.member_id = m.id AND a.status IN ('pending', 'confirmed', 'in_progress')
                       AND a.busy && tstzmultirange(tstzrange(v_now, v_now + make_interval(mins => d.mins + s.buffer_min)))
                    UNION ALL
                    SELECT t.starts_at, t.ends_at FROM staff_time_off t WHERE t.member_id = m.id) x
             WHERE tstzrange(x.b_start, x.b_end) && tstzrange(v_now, v_now + make_interval(mins => d.mins + s.buffer_min))
           ) busy ON TRUE
     WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
       AND (v_all OR m.id = v_me)
     ORDER BY 6 DESC, 8 DESC, u.full_name;
END $$;
REVOKE ALL ON FUNCTION app.walk_in_options(BIGINT, BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.walk_in_options(BIGINT, BIGINT) TO app_api;

-- 085 dagi ta'rif; farqi: xizmat qatori (bufer, xona) ham ushlash bloki ichida, xona yo'qligi alohida xato (P0424)
CREATE OR REPLACE FUNCTION app.walk_in_book(p_business BIGINT, p_member BIGINT, p_service BIGINT, p_client_name TEXT,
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
    -- Mutaxassis bo'sh, faqat xona/kreslo band: "bo'sh mutaxassis yo'q" deb adashtirmaymiz
    IF EXISTS (SELECT 1 FROM app.walk_in_options(p_business, p_service) o
                WHERE NOT o.room_free AND o.busy_until IS NULL AND (o.on_shift OR v_outside)
                  AND (p_member IS NULL OR o.member_id = p_member))
       AND NOT EXISTS (SELECT 1 FROM app.walk_in_options(p_business, p_service) o
                        WHERE o.free AND (o.on_shift OR v_outside) AND (p_member IS NULL OR o.member_id = p_member)) THEN
        RAISE EXCEPTION 'resource_busy' USING ERRCODE = 'P0424';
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
            INSERT INTO appointment_services (business_id, appointment_id, service_id, service_name, price, duration_min,
                                              added_by)
            VALUES (p_business, v_id, p_service, v_name, v.price, v.duration_min, v_uid);
        -- Bir ustaga bir paytda ikki so'rov (usta o'zi va qabulxona): deadlock ham "band" degani (079 bilan bir xil)
        EXCEPTION WHEN exclusion_violation OR deadlock_detected THEN
            CONTINUE;
        END;
        INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
        VALUES (p_business, v_uid, 'create', 'appointment', v_id,
                jsonb_build_object('member_id', v.member_id, 'service_id', p_service, 'walk_in', TRUE,
                                   'any_staff', p_member IS NULL, 'outside_hours', v_outside));
        RETURN v_id;
    END LOOP;

    RAISE EXCEPTION 'nobody_free' USING ERRCODE = 'P0423';
END $$;
