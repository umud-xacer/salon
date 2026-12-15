-- Ish vaqti yagona qoidaga keltirildi (TZ 2026-12-15, bagaty misoli).
--
-- Muammo: ikki alohida manba bor edi va har kim o'zinikini o'qirdi:
--   * business_hours  — "Ish vaqti" (muassasa sozlamasi). Ilova/sayt "bugun HH–HH" va "Hozir ochiq" ni SHUNDAN ko'rsatardi;
--   * staff_schedules — usta "Ish jadvali" (panel). Bo'sh vaqtlar (slots_core, in_shift) FAQAT shundan hisoblanardi,
--     muassasa ish vaqti esa jadvali umuman yo'q ustagagina ishlatilardi.
--   Natija: bagaty (yakka, Madina) — ilovada seshanba "00:00–20:00", panelda "00:00–12:00", bron 12:00 da tugaydi;
--   yakshanba muassasa yopiq (ish vaqti kiritilmagan), lekin jadvalda 09–18 — "yopiq" kunga bron ochiq edi.
--
-- Yagona qoida (app.member_windows) — usta qachon bron qabul qiladi:
--   1) kunlik reja (staff_days, tabel): dam/ta'til/kasal — yo'q; alohida smena — aynan shu oraliq (direktor qo'lda
--      belgilagan istisno, ish vaqti bilan kesilmaydi);
--   2) aks holda haftalik jadval, muassasa shu kungi ish vaqti bilan KESISHMASI (muassasa yopiq kuni — bron yo'q);
--      muassasa ish vaqtini umuman kiritmagan bo'lsa — jadvalning o'zi;
--   3) jadvali yo'q usta — muassasa ish vaqti (avvalgidek).
-- Mijozga ko'rinadigan ish vaqti (app.business_week_hours) — shu oynalardan: har kun eng erta boshlanish va eng kech
-- tugash (bron qilinadigan faol ustalar bo'yicha). Usta yo'q muassasa (masalan, dorixona) — muassasa ish vaqti.
-- "Hozir ochiq" (app.business_open_now) — hozir kamida bitta usta oynasi ichida (kunlik reja ham hisobga olinadi).

CREATE OR REPLACE FUNCTION app.member_weekday_windows(p_member BIGINT, p_weekday INTEGER)
RETURNS TABLE (s TIME, e TIME)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_business BIGINT;
    v_has      BOOLEAN;
BEGIN
    SELECT m.business_id INTO v_business FROM business_members m WHERE m.id = p_member;
    IF NOT FOUND THEN
        RETURN;
    END IF;
    v_has := EXISTS (SELECT 1 FROM business_hours h WHERE h.business_id = v_business);
    IF EXISTS (SELECT 1 FROM staff_schedules ss WHERE ss.member_id = p_member) THEN
        RETURN QUERY
        SELECT x.s, x.e
          FROM (SELECT CASE WHEN v_has THEN greatest(ss.start_time, bh.opens_at) ELSE ss.start_time END AS s,
                       CASE WHEN v_has THEN least(ss.end_time, bh.closes_at) ELSE ss.end_time END AS e
                  FROM staff_schedules ss
                  LEFT JOIN business_hours bh ON bh.business_id = v_business AND bh.weekday = ss.weekday
                 WHERE ss.member_id = p_member AND ss.weekday = p_weekday
                   AND (NOT v_has OR bh.business_id IS NOT NULL)) x
         WHERE x.s < x.e
         ORDER BY x.s;
    ELSE
        RETURN QUERY
        SELECT bh.opens_at, bh.closes_at FROM business_hours bh
         WHERE bh.business_id = v_business AND bh.weekday = p_weekday;
    END IF;
END $$;

CREATE OR REPLACE FUNCTION app.member_windows(p_member BIGINT, p_day DATE)
RETURNS TABLE (s TIME, e TIME)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_plan RECORD;
BEGIN
    SELECT * INTO v_plan FROM staff_days sd WHERE sd.member_id = p_member AND sd.day = p_day;
    IF v_plan.kind IS NOT NULL AND v_plan.kind <> 'work' THEN
        RETURN;
    END IF;
    IF v_plan.start_time IS NOT NULL THEN
        s := v_plan.start_time;
        e := v_plan.end_time;
        RETURN NEXT;
        RETURN;
    END IF;
    RETURN QUERY SELECT w.s, w.e FROM app.member_weekday_windows(p_member, extract(isodow FROM p_day)::int) w;
END $$;

-- Mijozga ko'rinadigan haftalik ish vaqti (katalog, sayt, SEO)
CREATE OR REPLACE FUNCTION app.business_week_hours(p_business BIGINT)
RETURNS TABLE (weekday SMALLINT, opens_at TIME, closes_at TIME)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
#variable_conflict use_column
BEGIN
    IF NOT (app.business_is_public(p_business) OR p_business = ANY (app.my_business_ids())) THEN
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM business_members m JOIN users u ON u.id = m.user_id AND u.status = 'active'
                    WHERE m.business_id = p_business AND m.is_active AND m.is_bookable) THEN
        RETURN QUERY SELECT h.weekday::smallint, h.opens_at, h.closes_at FROM business_hours h
                      WHERE h.business_id = p_business ORDER BY h.weekday;
        RETURN;
    END IF;
    RETURN QUERY
    SELECT d::smallint, min(w.s), max(w.e)
      FROM generate_series(1, 7) d
     CROSS JOIN business_members m
      JOIN users u ON u.id = m.user_id AND u.status = 'active'
     CROSS JOIN LATERAL app.member_weekday_windows(m.id, d) w
     WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
     GROUP BY d
     ORDER BY d;
END $$;

-- Hozir ochiqmi: kamida bitta bron qilinadigan usta hozir ish oynasida (usta yo'q bo'lsa — muassasa ish vaqti)
CREATE OR REPLACE FUNCTION app.business_open_now(p_business BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_tz  TEXT;
    v_now TIMESTAMP;
BEGIN
    SELECT b.timezone INTO v_tz FROM businesses b WHERE b.id = p_business;
    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;
    v_now := now() AT TIME ZONE v_tz;
    IF NOT EXISTS (SELECT 1 FROM business_members m JOIN users u ON u.id = m.user_id AND u.status = 'active'
                    WHERE m.business_id = p_business AND m.is_active AND m.is_bookable) THEN
        RETURN EXISTS (SELECT 1 FROM business_hours h
                        WHERE h.business_id = p_business AND h.weekday = extract(isodow FROM v_now)
                          AND v_now::time >= h.opens_at AND v_now::time < h.closes_at);
    END IF;
    RETURN EXISTS (SELECT 1 FROM business_members m
                     JOIN users u ON u.id = m.user_id AND u.status = 'active'
                    CROSS JOIN LATERAL app.member_windows(m.id, v_now::date) w
                    WHERE m.business_id = p_business AND m.is_active AND m.is_bookable
                      AND v_now::time >= w.s AND v_now::time < w.e);
END $$;

CREATE OR REPLACE FUNCTION app.slots_core(p_member BIGINT, p_service BIGINT, p_day DATE, p_step INTEGER, p_exclude BIGINT)
RETURNS TABLE (slot_start TIMESTAMPTZ, slot_end TIMESTAMPTZ, slot_time TEXT)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_business BIGINT;
    v_tz       TEXT;
    v_duration INTERVAL;
    v_buffer   INTERVAL;
    v_today    DATE;
    v_need     BIGINT[];
BEGIN
    IF p_step NOT IN (5, 10, 15, 20, 30, 60) THEN
        RAISE EXCEPTION 'invalid_step' USING ERRCODE = '22023';
    END IF;

    SELECT m.business_id, b.timezone, make_interval(mins => coalesce(ms.custom_duration, s.duration_min)),
           make_interval(mins => s.buffer_min)
      INTO v_business, v_tz, v_duration, v_buffer
      FROM business_members m
      JOIN users u            ON u.id = m.user_id AND u.status = 'active'
      JOIN businesses b       ON b.id = m.business_id
      JOIN member_services ms ON ms.member_id = m.id AND ms.service_id = p_service
      JOIN services s         ON s.id = ms.service_id AND s.is_active
     WHERE m.id = p_member AND m.is_active AND m.is_bookable;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;

    v_today := (now() AT TIME ZONE v_tz)::date;
    IF p_day < v_today OR p_day > v_today + 60 THEN
        RAISE EXCEPTION 'date_out_of_range' USING ERRCODE = '22023';
    END IF;
    v_need := app.service_resource_ids(p_service);
    RETURN QUERY
    WITH work AS (
        -- Ish oynalari yagona manbadan (app.member_windows): kunlik reja -> haftalik jadval ∩ muassasa ish vaqti
        SELECT (p_day + w.s) AT TIME ZONE v_tz AS w_start, (p_day + w.e) AT TIME ZONE v_tz AS w_end
          FROM app.member_windows(p_member, p_day) w
    ), busy AS (
        SELECT lower(r) AS b_start, upper(r) AS b_end
          FROM appointments a, unnest(a.busy) r
         WHERE a.member_id = p_member AND a.status IN ('pending', 'confirmed', 'in_progress')
           AND a.id IS DISTINCT FROM p_exclude
           AND a.busy && tstzmultirange(tstzrange(p_day::timestamp AT TIME ZONE v_tz,
                                                  (p_day + 1)::timestamp AT TIME ZONE v_tz))
        UNION ALL
        SELECT t.starts_at, t.ends_at FROM staff_time_off t
         WHERE t.member_id = p_member
           AND tstzrange(t.starts_at, t.ends_at) && tstzrange(p_day::timestamp AT TIME ZONE v_tz,
                                                              (p_day + 1)::timestamp AT TIME ZONE v_tz)
    ), candidates AS (
        SELECT g AS c_start
          FROM work w, generate_series(w.w_start, w.w_end - v_duration, make_interval(mins => p_step)) g
        UNION
        SELECT b.b_end FROM busy b, work w
         WHERE b.b_end >= w.w_start AND b.b_end <= w.w_end - v_duration
    )
    SELECT c.c_start, c.c_start + v_duration, to_char(c.c_start AT TIME ZONE v_tz, 'HH24:MI')
      FROM candidates c
     WHERE c.c_start >= now()
       AND NOT EXISTS (SELECT 1 FROM busy b
                        WHERE tstzrange(b.b_start, b.b_end) && tstzrange(c.c_start, c.c_start + v_duration + v_buffer))
       AND (cardinality(v_need) = 0 OR EXISTS (
                SELECT 1 FROM unnest(v_need) rid WHERE app.resource_free(rid, c.c_start, c.c_start + v_duration, p_exclude)))
     ORDER BY c.c_start;
END $$;


CREATE OR REPLACE FUNCTION app.in_shift(p_member BIGINT, p_start TIMESTAMPTZ, p_end TIMESTAMPTZ) RETURNS BOOLEAN
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_business BIGINT;
    v_tz       TEXT;
    v_day      DATE;
BEGIN
    SELECT m.business_id, b.timezone INTO v_business, v_tz
      FROM business_members m JOIN businesses b ON b.id = m.business_id WHERE m.id = p_member;
    v_day := (p_start AT TIME ZONE v_tz)::date;
    RETURN EXISTS (SELECT 1 FROM app.member_windows(p_member, v_day) w
                    WHERE (v_day + w.s) AT TIME ZONE v_tz <= p_start AND p_end <= (v_day + w.e) AT TIME ZONE v_tz);
END $$;


REVOKE ALL ON FUNCTION app.member_weekday_windows(BIGINT, INTEGER), app.member_windows(BIGINT, DATE) FROM PUBLIC, app_api;
REVOKE ALL ON FUNCTION app.business_week_hours(BIGINT), app.business_open_now(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.business_week_hours(BIGINT), app.business_open_now(BIGINT) TO app_api;
