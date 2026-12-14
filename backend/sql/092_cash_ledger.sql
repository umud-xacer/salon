-- 092: Kassa va hisob-kitob sodda ko'rinishda (2026-12-14): har mijozdan qancha olindi, qancha chegirma, qancha bonus;
-- ko'chadan (yozilmasdan) kelgan mijozni kassaning o'zidan yozish.
--
-- appointments.discount — avvalgidek narxdan ayirilgan JAMI summa (to'lov, oylik va hisobot formulalari o'zgarmaydi).
-- bonus_amount — uning ichidagi bonus qismi: "har N-tashrif" sodiqlik bonusi yoki kassir qo'lda yozgan bonus.
-- Ekranda: chegirma = discount - bonus_amount, bonus = bonus_amount.

ALTER TABLE appointments
    ADD COLUMN bonus_amount BIGINT NOT NULL DEFAULT 0,
    ADD COLUMN walk_in_key  UUID;                  -- bitta "Saqlash" ikki marta yuborilsa, ikkinchi yozuv va to'lov chiqmasin

ALTER TABLE appointments DISABLE TRIGGER USER;     -- eski bronlarga xabar ham, updated_at ham tegmasin
UPDATE appointments SET bonus_amount = discount WHERE discount_source = 'loyalty' AND discount > 0;
ALTER TABLE appointments ENABLE TRIGGER USER;

ALTER TABLE appointments ADD CONSTRAINT bonus_inside_discount CHECK (bonus_amount BETWEEN 0 AND discount);
CREATE UNIQUE INDEX appointments_walk_in_key ON appointments (business_id, walk_in_key) WHERE walk_in_key IS NOT NULL;

-- Ismi so'ralmagan mijozlar: har biriga yangi karta ochilmaydi, muassasada bitta umumiy yozuv
ALTER TABLE business_clients ADD COLUMN is_walk_in BOOLEAN NOT NULL DEFAULT FALSE;
CREATE UNIQUE INDEX business_clients_walk_in ON business_clients (business_id) WHERE is_walk_in;

CREATE FUNCTION app.sync_bonus_amount() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF app.is_app_role() AND NEW.bonus_amount IS DISTINCT FROM (CASE WHEN TG_OP = 'UPDATE' THEN OLD.bonus_amount ELSE 0 END) THEN
        RAISE EXCEPTION 'bonus_direct_write' USING ERRCODE = '42501';
    END IF;
    IF TG_OP = 'INSERT' AND NEW.discount_source = 'loyalty' THEN
        NEW.bonus_amount := NEW.discount;
    END IF;
    NEW.bonus_amount := least(NEW.bonus_amount, NEW.discount);   -- chegirma qayta hisoblansa, bonus undan oshmasin
    RETURN NEW;
END $$;
CREATE TRIGGER appointments_bonus BEFORE INSERT OR UPDATE OF discount, bonus_amount ON appointments
    FOR EACH ROW EXECUTE FUNCTION app.sync_bonus_amount();


-- Kassir chegirma va bonusni so'mda yozadi. To'lovi tasdiqlangan bronda — avval to'lov qaytariladi.
CREATE FUNCTION app.set_visit_discount(p_business BIGINT, p_appointment BIGINT, p_discount BIGINT, p_bonus BIGINT)
RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    a RECORD;
BEGIN
    IF NOT app.has_perm(p_business, 'payments.accept') THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT status, total_price, discount, bonus_amount, payment_confirmed_at INTO a
      FROM appointments WHERE id = p_appointment AND business_id = p_business FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    IF a.status IN ('cancelled', 'no_show') THEN
        RAISE EXCEPTION 'not_payable' USING ERRCODE = 'P0412';
    END IF;
    IF a.payment_confirmed_at IS NOT NULL THEN
        RAISE EXCEPTION 'discount_locked' USING ERRCODE = 'P0475';
    END IF;
    IF p_discount IS NULL OR p_bonus IS NULL OR p_discount < 0 OR p_bonus < 0
       OR p_discount + p_bonus > a.total_price - app._paid_sum(p_appointment) THEN
        RAISE EXCEPTION 'discount_too_big' USING ERRCODE = 'P0476';
    END IF;

    UPDATE appointments
       SET discount = p_discount + p_bonus, bonus_amount = p_bonus, updated_at = now(),
           -- 'hot' foizi bron ko'chirilganda qayta hisoblanadi — qo'lda yozilgani o'chib ketmasin
           discount_source = CASE WHEN discount_source = 'hot' THEN NULL ELSE discount_source END
     WHERE id = p_appointment;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_business, app.uid(), 'discount', 'appointment', p_appointment,
            jsonb_build_object('discount', jsonb_build_array(a.discount - a.bonus_amount, p_discount),
                               'bonus', jsonb_build_array(a.bonus_amount, p_bonus)));
END $$;


-- Ko'chadan kelgan mijoz: xizmat allaqachon ko'rsatilgan, kassada bitta amal bilan yoziladi (tashrif + chegirma + to'lov).
-- "Tezkor qabul"dan (walk_in_book) farqi: usta hozir bo'sh bo'lishi shart emas, ism va telefon ixtiyoriy.
-- p_method NULL — pul hali olinmagan (qarz bo'lib qoladi). p_expected — ekranda ko'ringan narx: o'zgargan bo'lsa yozilmaydi.
CREATE FUNCTION app.cash_walk_in(p_business BIGINT, p_member BIGINT, p_services BIGINT[], p_name TEXT, p_phone TEXT,
                                 p_discount BIGINT, p_bonus BIGINT, p_method TEXT, p_note TEXT, p_expected BIGINT, p_key UUID)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_tz     TEXT;
    v_now    TIMESTAMPTZ := date_trunc('minute', now());
    v_start  TIMESTAMPTZ;
    v_client BIGINT;
    v_id     BIGINT;
    v_total  BIGINT;
    v_mins   INTEGER;
    v_found  INTEGER;
BEGIN
    IF NOT (app.has_perm(p_business, 'payments.accept') AND app.has_perm(p_business, 'appointments.manage')) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(p_business || ':' || p_key, 92));
    SELECT id INTO v_id FROM appointments WHERE business_id = p_business AND walk_in_key = p_key;
    IF FOUND THEN
        RETURN v_id;                                   -- takroriy yuborish: hech narsa yozilmaydi
    END IF;

    IF NOT EXISTS (SELECT 1 FROM business_members m WHERE m.id = p_member AND m.business_id = p_business AND m.is_active) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    SELECT count(*), coalesce(sum(coalesce(ms.custom_price, s.price)), 0),
           coalesce(sum(coalesce(ms.custom_duration, s.duration_min)), 0)
      INTO v_found, v_total, v_mins
      FROM unnest(p_services) x(id)
      JOIN services s ON s.id = x.id AND s.business_id = p_business AND s.is_active
      LEFT JOIN member_services ms ON ms.member_id = p_member AND ms.service_id = s.id;
    IF v_found = 0 OR v_found <> cardinality(p_services) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF v_total IS DISTINCT FROM p_expected THEN
        RAISE EXCEPTION 'price_changed' USING ERRCODE = 'P0477';
    END IF;
    IF p_discount < 0 OR p_bonus < 0 OR p_discount + p_bonus > v_total THEN
        RAISE EXCEPTION 'discount_too_big' USING ERRCODE = 'P0476';
    END IF;

    IF p_phone IS NOT NULL THEN
        INSERT INTO business_clients (business_id, full_name, phone)
        VALUES (p_business, coalesce(p_name, p_phone), p_phone)
        ON CONFLICT (business_id, phone) DO UPDATE SET full_name = business_clients.full_name
        RETURNING id INTO v_client;
    ELSIF p_name IS NOT NULL THEN
        INSERT INTO business_clients (business_id, full_name) VALUES (p_business, p_name) RETURNING id INTO v_client;
    ELSE
        INSERT INTO business_clients (business_id, full_name, is_walk_in)
        VALUES (p_business, 'Ko''chadan kelgan mijoz', TRUE)
        ON CONFLICT (business_id) WHERE is_walk_in DO UPDATE SET is_walk_in = TRUE
        RETURNING id INTO v_client;
    END IF;

    -- Xizmat hozir tugadi. Yarim tundan keyin yozilsa ham bugungi kunda qoladi (kassa kuni bilan mos)
    SELECT b.timezone INTO v_tz FROM businesses b WHERE b.id = p_business;
    v_mins  := least(greatest(v_mins, 1), 720);
    v_start := greatest(v_now - make_interval(mins => v_mins), (v_now AT TIME ZONE v_tz)::date::timestamp AT TIME ZONE v_tz);

    INSERT INTO appointments (business_id, client_id, member_id, starts_at, ends_at, status, source, total_price,
                              client_note, created_by, checked_in_at, completed_at, walk_in_key)
    VALUES (p_business, v_client, p_member, v_start, v_start + make_interval(mins => v_mins), 'completed', 'walk_in', v_total,
            p_note, app.uid(), now(), now(), p_key)
    RETURNING id INTO v_id;
    INSERT INTO appointment_services (business_id, appointment_id, service_id, service_name, price, duration_min, added_by)
    SELECT p_business, v_id, s.id, s.name, coalesce(ms.custom_price, s.price), coalesce(ms.custom_duration, s.duration_min),
           app.uid()
      FROM unnest(p_services) WITH ORDINALITY x(id, o)
      JOIN services s ON s.id = x.id
      LEFT JOIN member_services ms ON ms.member_id = p_member AND ms.service_id = s.id
     ORDER BY x.o;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_business, app.uid(), 'create', 'appointment', v_id,
            jsonb_build_object('member_id', p_member, 'walk_in', TRUE, 'cash_desk', TRUE, 'price', v_total));

    IF p_discount + p_bonus > 0 THEN
        PERFORM app.set_visit_discount(p_business, v_id, p_discount, p_bonus);
    END IF;
    IF p_method IS NOT NULL OR v_total = p_discount + p_bonus THEN
        PERFORM app.confirm_payment(p_business, v_id, coalesce(p_method, 'cash'), NULL);
    END IF;
    RETURN v_id;
END $$;

REVOKE ALL ON FUNCTION app.set_visit_discount(BIGINT, BIGINT, BIGINT, BIGINT),
                       app.cash_walk_in(BIGINT, BIGINT, BIGINT[], TEXT, TEXT, BIGINT, BIGINT, TEXT, TEXT, BIGINT, UUID) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.set_visit_discount(BIGINT, BIGINT, BIGINT, BIGINT),
                          app.cash_walk_in(BIGINT, BIGINT, BIGINT[], TEXT, TEXT, BIGINT, BIGINT, TEXT, TEXT, BIGINT, UUID) TO app_api;
