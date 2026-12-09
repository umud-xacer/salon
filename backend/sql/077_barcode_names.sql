-- ════════════════════════════════════════════════════════════════════════════
--  Shtrix-kod -> mahsulot nomi: o'rganish keshi va tashqi manbalar keshi (TZ 2026-12-09)
--
--  barcode_names    — muassasa kod bilan mahsulot saqlaganda "shu kod = shu nom" yoziladi (o'rganish).
--                     Taklif tartibi (app.barcode_suggest):
--                       1) shu muassasaning o'zi yozgan nomi;
--                       2) "jamoa" nomi — kamida 2 ta BOSHQA-BOSHQA muassasa bir xil nom bergan bo'lsa.
--                          Bitta muassasa kiritgani boshqalarga ko'rinmaydi (shaxsiy nom/izoh sizib chiqmasin);
--                          narx, qoldiq va muassasa nomi hech qachon saqlanmaydi.
--  barcode_external — Open Food/Beauty/Products Facts, UPCitemdb javoblari keshi (topilmagani ham, 7 kun),
--                     shunda bir kod uchun tashqi xizmatga qayta-qayta so'rov ketmaydi.
--  Ikkala jadvalga ilova to'g'ridan-to'g'ri kira olmaydi: faqat quyidagi funksiyalar orqali va
--  'inventory.manage' huquqi bilan (huquq tekshiruvi funksiya ichida, app.has_perm).
-- ════════════════════════════════════════════════════════════════════════════

CREATE TABLE barcode_names (
    barcode     TEXT   NOT NULL CHECK (barcode ~ '^[0-9A-Za-z-]{4,64}$'),
    business_id BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    name        TEXT   NOT NULL CHECK (char_length(name) BETWEEN 2 AND 120),
    unit        TEXT   CHECK (char_length(unit) <= 20),
    category    TEXT   CHECK (char_length(category) <= 80),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (barcode, business_id)
);

CREATE TABLE barcode_external (
    barcode    TEXT PRIMARY KEY CHECK (barcode ~ '^[0-9]{8,14}$'),
    name       TEXT CHECK (name IS NULL OR char_length(name) BETWEEN 2 AND 120),
    category   TEXT CHECK (char_length(category) <= 80),
    source     TEXT NOT NULL CHECK (source IN ('openfoodfacts', 'openbeautyfacts', 'openproductsfacts', 'upcitemdb', 'none')),
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((source = 'none') = (name IS NULL))
);

ALTER TABLE barcode_names ENABLE ROW LEVEL SECURITY;
ALTER TABLE barcode_external ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON barcode_names, barcode_external FROM PUBLIC;
-- app_api ga hech qanday GRANT yo'q: o'qish ham, yozish ham faqat SECURITY DEFINER funksiyalar orqali

-- Mavjud mahsulotlardagi kodlar — o'rganish shu yerdan boshlanadi
INSERT INTO barcode_names (barcode, business_id, name, unit, category)
SELECT DISTINCT ON (p.barcode, p.business_id) p.barcode, p.business_id, left(btrim(p.name), 120), p.unit, p.category
  FROM products p
 WHERE p.barcode IS NOT NULL AND char_length(btrim(p.name)) >= 2
 ORDER BY p.barcode, p.business_id, p.id DESC
ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION app.barcode_suggest(p_business BIGINT, p_code TEXT)
RETURNS TABLE (name TEXT, unit TEXT, category TEXT, source TEXT, fetched_at TIMESTAMPTZ)
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT app.has_perm(p_business, 'inventory.manage') THEN
        RAISE EXCEPTION 'inventory.manage kerak' USING ERRCODE = '42501';
    END IF;
    -- 1) o'zimiz
    RETURN QUERY
        SELECT n.name, n.unit, n.category, 'own'::TEXT, n.updated_at
          FROM barcode_names n WHERE n.barcode = p_code AND n.business_id = p_business;
    IF FOUND THEN RETURN; END IF;
    -- 2) jamoa: kamida 2 ta muassasa bir xil (registr/bo'shliqsiz) nom bergan
    RETURN QUERY
        SELECT min(n.name), mode() WITHIN GROUP (ORDER BY n.unit), mode() WITHIN GROUP (ORDER BY n.category),
               'community'::TEXT, max(n.updated_at)
          FROM barcode_names n
         WHERE n.barcode = p_code AND n.business_id <> p_business
         GROUP BY lower(regexp_replace(btrim(n.name), '\s+', ' ', 'g'))
        HAVING count(DISTINCT n.business_id) >= 2
         ORDER BY count(DISTINCT n.business_id) DESC, max(n.updated_at) DESC
         LIMIT 1;
    IF FOUND THEN RETURN; END IF;
    -- 3) tashqi manba keshi (source = 'none' — yaqinda so'ralgan, topilmagan)
    RETURN QUERY
        SELECT e.name, NULL::TEXT, e.category, e.source, e.fetched_at
          FROM barcode_external e WHERE e.barcode = p_code;
END $$;

CREATE OR REPLACE FUNCTION app.barcode_learn(p_business BIGINT, p_code TEXT, p_name TEXT, p_unit TEXT, p_category TEXT)
RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT app.has_perm(p_business, 'inventory.manage') THEN
        RAISE EXCEPTION 'inventory.manage kerak' USING ERRCODE = '42501';
    END IF;
    INSERT INTO barcode_names (barcode, business_id, name, unit, category)
    VALUES (p_code, p_business, left(btrim(p_name), 120), p_unit, p_category)
    ON CONFLICT (barcode, business_id) DO UPDATE
       SET name = EXCLUDED.name, unit = EXCLUDED.unit, category = EXCLUDED.category, updated_at = now();
END $$;

CREATE OR REPLACE FUNCTION app.barcode_external_save(p_business BIGINT, p_code TEXT, p_name TEXT, p_category TEXT, p_source TEXT)
RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT app.has_perm(p_business, 'inventory.manage') THEN
        RAISE EXCEPTION 'inventory.manage kerak' USING ERRCODE = '42501';
    END IF;
    INSERT INTO barcode_external (barcode, name, category, source)
    VALUES (p_code, p_name, p_category, p_source)
    ON CONFLICT (barcode) DO UPDATE
       SET name = EXCLUDED.name, category = EXCLUDED.category, source = EXCLUDED.source, fetched_at = now();
END $$;

REVOKE ALL ON FUNCTION app.barcode_suggest(BIGINT, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.barcode_learn(BIGINT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.barcode_external_save(BIGINT, TEXT, TEXT, TEXT, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.barcode_suggest(BIGINT, TEXT) TO app_api;
GRANT EXECUTE ON FUNCTION app.barcode_learn(BIGINT, TEXT, TEXT, TEXT, TEXT) TO app_api;
GRANT EXECUTE ON FUNCTION app.barcode_external_save(BIGINT, TEXT, TEXT, TEXT, TEXT) TO app_api;
