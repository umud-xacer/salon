-- 089: lokatsiyani direktor o'zi qo'yadi, ilovada esa Super Admin tasdiqlagach ko'rinadi (TZ 2026-12-13).
-- Avval: panelda xarita faqat Super Admin'da edi; API orqali yozilgan joy esa tasdiqsiz darhol ilovaga chiqardi
-- (direktor ochgan filialniki ham).
-- Endi businesses.{region,city,address,location} — faqat TASDIQLANGAN qiymat (katalog, SEO, masofa shundan o'qiydi,
-- o'zgarmadi). Direktor saqlagani business_location_requests da turadi:
--   app.location_submit  — direktor/menejer ('business.manage') saqlaydi; bitta muassasada bitta so'rov;
--   app.location_review  — Super Admin tasdiqlaydi yoki sababi bilan qaytaradi. So'rov id har saqlashda yangi:
--                          Super Admin ko'rgan joydan boshqasini tasdiqlab yubormaydi.
-- Super Admin joyni o'zi o'zgartirsa, kutayotgan so'rov yopiladi. Mavjud lokatsiyalar tasdiqlangan hisoblanadi.

CREATE TABLE business_location_requests (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id   BIGINT NOT NULL UNIQUE REFERENCES businesses(id) ON DELETE CASCADE,
    status        VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'rejected')),
    region        VARCHAR(80),
    city          VARCHAR(80),
    address       TEXT,
    location      GEOGRAPHY(POINT, 4326) CHECK (location IS NULL OR (
                      ST_Y(location::geometry) BETWEEN 37 AND 46 AND ST_X(location::geometry) BETWEEN 55 AND 74)),
    submitted_by  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    submitted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at   TIMESTAMPTZ,
    reject_reason VARCHAR(500)
);
CREATE INDEX ON business_location_requests (submitted_at) WHERE status = 'pending';
ALTER TABLE business_location_requests ENABLE ROW LEVEL SECURITY;
GRANT SELECT ON business_location_requests TO app_api;        -- yozish faqat quyidagi funksiyalar orqali
CREATE POLICY manager_read ON business_location_requests FOR SELECT TO app_api
    USING (app.has_perm(business_id, 'business.manage'));     -- Super Admin'ga ham ochiq (has_perm)

-- 038 dagi himoya + manzil va lokatsiya: ilova roli bilan to'g'ridan-to'g'ri UPDATE faqat Super Admin'ga
CREATE OR REPLACE FUNCTION app.guard_businesses() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
BEGIN
    IF app.is_app_role() AND NOT app.is_superadmin() AND (
           NEW.status               IS DISTINCT FROM OLD.status
        OR NEW.created_by           IS DISTINCT FROM OLD.created_by
        OR NEW.parent_id            IS DISTINCT FROM OLD.parent_id
        OR NEW.rating_avg           IS DISTINCT FROM OLD.rating_avg
        OR NEW.rating_count         IS DISTINCT FROM OLD.rating_count
        OR NEW.is_active            IS DISTINCT FROM OLD.is_active
        OR NEW.subscription_ends_at IS DISTINCT FROM OLD.subscription_ends_at
        OR NEW.monthly_fee          IS DISTINCT FROM OLD.monthly_fee
        OR NEW.plan_id              IS DISTINCT FROM OLD.plan_id
        OR NEW.region               IS DISTINCT FROM OLD.region
        OR NEW.city                 IS DISTINCT FROM OLD.city
        OR NEW.address              IS DISTINCT FROM OLD.address
        OR NEW.location             IS DISTINCT FROM OLD.location) THEN
        RAISE EXCEPTION 'business_field_forbidden' USING ERRCODE = '42501';
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END $$;

-- Tasdiqlangan joy o'zgardi (tasdiqlash yoki Super Admin tahriri) — kutayotgan so'rov o'z kuchini yo'qotadi
CREATE FUNCTION app.close_location_request() RETURNS TRIGGER
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    DELETE FROM business_location_requests WHERE business_id = NEW.id;
    RETURN NULL;
END $$;
REVOKE ALL ON FUNCTION app.close_location_request() FROM PUBLIC;
CREATE TRIGGER close_location_request AFTER UPDATE ON businesses FOR EACH ROW
    WHEN (NEW.region IS DISTINCT FROM OLD.region OR NEW.city IS DISTINCT FROM OLD.city
          OR NEW.address IS DISTINCT FROM OLD.address OR NEW.location IS DISTINCT FROM OLD.location)
    EXECUTE FUNCTION app.close_location_request();

-- p_place: {region, city, address, lat, lng} — berilmagan kalit avvalgicha qoladi.
-- Natija TRUE — tasdiq kutilyapti; FALSE — tasdiqlangan joy bilan bir xil (so'rov kerak emas).
CREATE FUNCTION app.location_submit(p_business BIGINT, p_place JSONB) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    b   businesses%ROWTYPE;
    q   business_location_requests%ROWTYPE;
BEGIN
    IF NOT app.has_perm(p_business, 'business.manage') THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT * INTO b FROM businesses WHERE id = p_business FOR UPDATE;
    SELECT * INTO q FROM business_location_requests WHERE business_id = p_business;
    IF NOT FOUND THEN
        q.region := b.region; q.city := b.city; q.address := b.address; q.location := b.location;
    END IF;
    IF p_place ? 'region'  THEN q.region  := nullif(btrim(p_place ->> 'region'), '');  END IF;
    IF p_place ? 'city'    THEN q.city    := nullif(btrim(p_place ->> 'city'), '');    END IF;
    IF p_place ? 'address' THEN q.address := nullif(btrim(p_place ->> 'address'), ''); END IF;
    IF p_place ->> 'lat' IS NOT NULL AND p_place ->> 'lng' IS NOT NULL THEN
        q.location := ST_SetSRID(ST_MakePoint((p_place ->> 'lng')::float8, (p_place ->> 'lat')::float8), 4326)::geography;
    END IF;

    DELETE FROM business_location_requests WHERE business_id = p_business;
    IF q.region IS NOT DISTINCT FROM b.region AND q.city IS NOT DISTINCT FROM b.city
       AND q.address IS NOT DISTINCT FROM b.address AND q.location IS NOT DISTINCT FROM b.location THEN
        RETURN FALSE;
    END IF;
    INSERT INTO business_location_requests (business_id, region, city, address, location, submitted_by)
    VALUES (p_business, q.region, q.city, q.address, q.location, app.uid());
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_business, app.uid(), 'submit', 'location', p_business, p_place);
    RETURN TRUE;
END $$;

-- Sinov tugash paytida direktorning ishi bitgan, faqat bizning tasdig'imiz (yoki rad etilgan joyni to'g'rilash) qolgan:
-- muassasa yopilmaydi va o'chirilmaydi, kamida 2 kun qo'shiladi
ALTER TABLE trial_events DROP CONSTRAINT trial_events_event_check;
ALTER TABLE trial_events ADD CONSTRAINT trial_events_event_check
    CHECK (event IN ('signup', 'approved', 'rejected', 'sms_day3', 'tg_day4', 'converted', 'deleted', 'send_failed', 'extended'));
CREATE FUNCTION app.trial_extend(p_business BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_until TIMESTAMPTZ := now() + interval '2 days';
BEGIN
    UPDATE business_signups SET trial_ends_at = v_until
     WHERE business_id = p_business AND status = 'trial' AND trial_ends_at < v_until;
    IF NOT FOUND THEN
        RETURN FALSE;
    END IF;
    UPDATE businesses SET subscription_ends_at = v_until WHERE id = p_business AND subscription_ends_at < v_until;
    PERFORM app.trial_log(p_business, 'extended', FALSE, jsonb_build_object('until', v_until, 'reason', 'location'));
    RETURN TRUE;
END $$;
REVOKE ALL ON FUNCTION app.trial_extend(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.trial_extend(BIGINT) TO app_worker;

CREATE FUNCTION app.location_review(p_request BIGINT, p_approve BOOLEAN, p_reason TEXT) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    q   business_location_requests%ROWTYPE;
    v_b BIGINT;
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    -- Qulflash tartibi location_submit bilan bir xil: avval muassasa, keyin so'rov
    SELECT business_id INTO v_b FROM business_location_requests WHERE id = p_request;
    PERFORM 1 FROM businesses WHERE id = v_b FOR UPDATE;
    SELECT * INTO q FROM business_location_requests WHERE id = p_request AND status = 'pending' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'location_request_changed' USING ERRCODE = 'P0472';
    END IF;
    IF p_approve THEN
        UPDATE businesses SET region = q.region, city = q.city, address = q.address, location = q.location WHERE id = v_b;
        DELETE FROM business_location_requests WHERE id = p_request;
    ELSE
        UPDATE business_location_requests
           SET status = 'rejected', reviewed_at = now(), reject_reason = nullif(btrim(p_reason), '')
         WHERE id = p_request;
        PERFORM app.trial_extend(v_b);          -- sinovdagi muassasada joyni to'g'rilashga vaqt qolsin
    END IF;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v_b, app.uid(), CASE WHEN p_approve THEN 'approve' ELSE 'reject' END, 'location', v_b,
            jsonb_build_object('region', q.region, 'city', q.city, 'address', q.address,
                               'lat', ST_Y(q.location::geometry), 'lng', ST_X(q.location::geometry),
                               'reason', nullif(btrim(p_reason), '')));
    RETURN v_b;
END $$;

REVOKE ALL ON FUNCTION app.location_submit(BIGINT, JSONB), app.location_review(BIGINT, BOOLEAN, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.location_submit(BIGINT, JSONB), app.location_review(BIGINT, BOOLEAN, TEXT) TO app_api;

-- 064 dagi ta'rif; farqi — lokatsiya to'g'ridan-to'g'ri emas, tasdiqlash so'rovi sifatida yoziladi
CREATE OR REPLACE FUNCTION app.create_branch(p_head BIGINT, p_branch_name TEXT, p_region TEXT, p_city TEXT, p_address TEXT,
                                  p_lat DOUBLE PRECISION, p_lng DOUBLE PRECISION) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    h      businesses%ROWTYPE;
    v_name TEXT := btrim(coalesce(p_branch_name, ''));
    v_base TEXT;
    v_slug TEXT;
    v_n    INT := 1;
    v_id   BIGINT;
BEGIN
    IF NOT app.billing_owner(p_head) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT * INTO h FROM businesses WHERE id = p_head;
    IF h.parent_id IS NOT NULL THEN
        RAISE EXCEPTION 'branch_parent_invalid' USING ERRCODE = 'P0432';
    END IF;
    IF NOT app.business_operational(h.id) THEN
        RAISE EXCEPTION 'chain_inactive' USING ERRCODE = 'P0433';
    END IF;
    IF length(v_name) < 2 OR length(v_name) > 80 THEN
        RAISE EXCEPTION 'invalid_branch_name' USING ERRCODE = 'P0434';
    END IF;
    IF p_lat IS NULL OR p_lng IS NULL OR p_lat NOT BETWEEN -90 AND 90 OR p_lng NOT BETWEEN -180 AND 180 THEN
        RAISE EXCEPTION 'location_required' USING ERRCODE = 'P0435';
    END IF;

    v_base := left(h.slug || '-' || coalesce(nullif(btrim(regexp_replace(lower(v_name), '[^a-z0-9]+', '-', 'g'), '-'), ''),
                                             'filial'), 130);
    v_base := btrim(v_base, '-');
    v_slug := v_base;
    WHILE EXISTS (SELECT 1 FROM businesses WHERE slug = v_slug) LOOP
        v_n := v_n + 1;
        v_slug := v_base || '-' || v_n;
    END LOOP;

    INSERT INTO businesses (name, slug, category_id, region, city, address, status, created_by, parent_id, branch_name,
                            plan_id, monthly_fee, is_solo_mode)
    VALUES (h.name, v_slug, h.category_id, nullif(btrim(p_region), ''), nullif(btrim(p_city), ''),
            nullif(btrim(p_address), ''), 'active', app.uid(), h.id, v_name, h.plan_id, h.monthly_fee, FALSE)
    RETURNING id INTO v_id;

    INSERT INTO business_hours (business_id, weekday, opens_at, closes_at)
    SELECT v_id, weekday, opens_at, closes_at FROM business_hours WHERE business_id = h.id;
    INSERT INTO business_members (business_id, user_id, role, is_bookable)
    VALUES (v_id, app.uid(), 'owner', FALSE);
    INSERT INTO business_modules (business_id, module_code, enabled, expires_at, source)
    SELECT v_id, module_code, enabled, expires_at, source FROM business_modules WHERE business_id = h.id;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v_id, app.uid(), 'create', 'branch', v_id,
            jsonb_build_object('parent_id', h.id, 'branch_name', v_name, 'by', 'director'));

    -- Joyi Super Admin tasdiqlagach ilovaga chiqadi (lokatsiyasiz filial katalogda ko'rinmaydi)
    INSERT INTO business_location_requests (business_id, region, city, address, location, submitted_by)
    SELECT b.id, b.region, b.city, b.address, ST_SetSRID(ST_MakePoint(p_lng, p_lat), 4326)::geography, app.uid()
      FROM businesses b WHERE b.id = v_id;

    PERFORM app.billing_activate(v_id);
    RETURN v_id;
END $$;

-- 070 dagi ta'rif; farqi: direktor joyni qo'ygan bo'lsa qadam bajarilgan ('location'), tasdiq kutilayotgani alohida
-- ('location_pending') — sinov oxirida muassasa Super Admin kechikkani uchun o'chirilmaydi (worker.trial_watch)
CREATE OR REPLACE FUNCTION app.trial_readiness(p_business BIGINT) RETURNS JSONB
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    b   businesses%ROWTYPE;
    s   business_signups%ROWTYPE;
    r   JSONB;
    v_since TIMESTAMPTZ;
    v_wait  BOOLEAN;
BEGIN
    -- SECURITY DEFINER ichida current_user — egasi, shuning uchun ulanish roli (session_user) tekshiriladi
    IF session_user::text IN ('app_api', 'app_auth')
       AND NOT (app.is_superadmin() OR p_business = ANY (app.my_business_ids())) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT * INTO b FROM businesses WHERE id = p_business;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    SELECT * INTO s FROM business_signups WHERE business_id = p_business;
    v_since := coalesce(s.trial_started_at, s.created_at, b.created_at);
    v_wait := EXISTS (SELECT 1 FROM business_location_requests q
                       WHERE q.business_id = p_business AND q.status = 'pending' AND q.location IS NOT NULL);
    r := jsonb_build_object(
        -- kirgan yoki ochiq sessiyada ishlagan (sessiya yangilanishi — refresh token) yoki biror amal bajarilgan
        'logged_in', EXISTS (SELECT 1 FROM users u WHERE u.id = s.owner_user_id AND u.last_login_at >= v_since)
                  OR EXISTS (SELECT 1 FROM refresh_tokens rt WHERE rt.user_id = s.owner_user_id AND rt.created_at >= v_since)
                  OR EXISTS (SELECT 1 FROM audit_logs a WHERE a.business_id = b.id AND a.created_at >= v_since
                               AND coalesce(a.changes ->> 'by', '') <> 'self_signup'),
        'services', EXISTS (SELECT 1 FROM services x WHERE x.business_id = b.id AND x.is_active),
        'staff', EXISTS (SELECT 1 FROM business_members m JOIN member_services ms ON ms.member_id = m.id
                          JOIN services x ON x.id = ms.service_id AND x.is_active
                         WHERE m.business_id = b.id AND m.is_active AND m.is_bookable),
        'hours', EXISTS (SELECT 1 FROM business_hours h WHERE h.business_id = b.id),
        'location', b.location IS NOT NULL OR v_wait,
        'location_pending', v_wait,
        'photos', EXISTS (SELECT 1 FROM business_photos p WHERE p.business_id = b.id),
        'visible', b.status = 'active' AND b.is_listed AND b.location IS NOT NULL AND app.has_public_offer(b.id)
                   AND EXISTS (SELECT 1 FROM business_categories c WHERE c.id = b.category_id AND c.is_active));
    RETURN r || jsonb_build_object('all_filled', (r ->> 'services')::bool AND (r ->> 'staff')::bool
                                                 AND (r ->> 'hours')::bool AND (r ->> 'location')::bool);
END $$;

-- 070 dagi ta'rif; farqi — ro'yxatdan o'tishda xaritada belgilangan joy ham tasdiqlash so'rovi bo'lib yoziladi
CREATE OR REPLACE FUNCTION app.self_signup(p_name TEXT, p_category BIGINT, p_team_size TEXT, p_region TEXT, p_city TEXT,
                                p_address TEXT, p_contact_phone TEXT, p_lat DOUBLE PRECISION,
                                p_lng DOUBLE PRECISION) RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_uid  BIGINT := app.uid();
    v_name TEXT := btrim(coalesce(p_name, ''));
    v_base TEXT;
    v_slug TEXT;
    v_n    INT := 1;
    v_id   BIGINT;
    v_plan RECORD;
    v_solo BOOLEAN := p_team_size = '1';
BEGIN
    IF v_uid IS NULL OR app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF EXISTS (SELECT 1 FROM business_members WHERE user_id = v_uid AND is_active) THEN
        RAISE EXCEPTION 'already_member' USING ERRCODE = 'P0460';
    END IF;
    IF length(v_name) < 2 OR length(v_name) > 120 THEN
        RAISE EXCEPTION 'invalid_name' USING ERRCODE = 'P0461';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM business_categories WHERE id = p_category AND is_active) THEN
        RAISE EXCEPTION 'invalid_category' USING ERRCODE = 'P0462';
    END IF;
    IF p_team_size NOT IN ('1', '2-5', '6-10', '11-20', '21+') THEN
        RAISE EXCEPTION 'invalid_team_size' USING ERRCODE = 'P0463';
    END IF;
    IF (p_lat IS NULL) <> (p_lng IS NULL) OR p_lat NOT BETWEEN -90 AND 90 OR p_lng NOT BETWEEN -180 AND 180 THEN
        RAISE EXCEPTION 'invalid_location' USING ERRCODE = 'P0464';
    END IF;

    -- Slug: nomdan (lotin harflar), band bo'lsa -2, -3 ...
    v_base := btrim(regexp_replace(lower(replace(replace(v_name, '''', ''), 'ʻ', '')), '[^a-z0-9]+', '-', 'g'), '-');
    v_base := left(coalesce(nullif(v_base, ''), 'salon'), 120);
    v_slug := v_base;
    WHILE EXISTS (SELECT 1 FROM businesses WHERE slug = v_slug) LOOP
        v_n := v_n + 1;
        v_slug := v_base || '-' || v_n;
    END LOOP;

    SELECT id, monthly_fee INTO v_plan FROM billing_plans WHERE is_active ORDER BY sort_order, id LIMIT 1;
    INSERT INTO businesses (name, slug, category_id, region, city, address, phone, status, is_listed, created_by,
                            plan_id, monthly_fee, is_solo_mode, signup_source)
    VALUES (v_name, v_slug, p_category, nullif(btrim(p_region), ''), nullif(btrim(p_city), ''),
            nullif(btrim(p_address), ''), nullif(btrim(p_contact_phone), ''), 'pending', FALSE, v_uid,
            v_plan.id, coalesce(v_plan.monthly_fee, 199000), v_solo, 'self')
    RETURNING id INTO v_id;

    -- Xaritada belgilangan joy: Super Admin tasdig'ini kutadi
    IF p_lat IS NOT NULL THEN
        INSERT INTO business_location_requests (business_id, region, city, address, location, submitted_by)
        SELECT b.id, b.region, b.city, b.address, ST_SetSRID(ST_MakePoint(p_lng, p_lat), 4326)::geography, v_uid
          FROM businesses b WHERE b.id = v_id;
    END IF;

    -- Turning standart ish vaqti (dushanba-shanba) — direktor keyin o'zgartiradi
    INSERT INTO business_hours (business_id, weekday, opens_at, closes_at)
    SELECT v_id, d, c.opens_at, c.closes_at FROM business_categories c, generate_series(1, 6) d WHERE c.id = p_category;
    INSERT INTO business_members (business_id, user_id, role, is_bookable) VALUES (v_id, v_uid, 'owner', FALSE);
    INSERT INTO business_modules (business_id, module_code, enabled)
    SELECT v_id, code, TRUE FROM modules WHERE code IN ('booking', 'finance', 'inventory', 'payroll', 'reviews');
    IF v_solo THEN
        PERFORM app.solo_apply(v_id);
    END IF;
    INSERT INTO business_signups (business_id, owner_user_id, team_size, contact_phone)
    VALUES (v_id, v_uid, p_team_size, nullif(btrim(p_contact_phone), ''));
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v_id, v_uid, 'create', 'business', v_id, jsonb_build_object('by', 'self_signup', 'team_size', p_team_size));
    PERFORM app.trial_log(v_id, 'signup', FALSE, jsonb_build_object('team_size', p_team_size, 'category_id', p_category));
    RETURN v_id;
END $$;
