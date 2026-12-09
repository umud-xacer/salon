-- ════════════════════════════════════════════════════════════════════════════
--  Xodimlarga ombordan alohida tovar taqsimlash va qoldiq nazorati (TZ 2026-12-09)
--
--  Umumiy ombor (products.current_qty) va har bir xodimning qo'lidagi qoldiq (staff_stock) alohida.
--    issue  — ombordan xodimga berish: umumiy qoldiq kamayadi (stock_movements 'to_staff'), xodimniki ko'payadi.
--             Omborda yetarli bo'lmasa — rad (P0414, 014 dagi tekshiruv).
--    usage  — xodim o'ziga berilgan tovarni sarfladi: faqat xodim qoldig'i kamayadi (umumiy ombor allaqachon ayirilgan).
--    return — xodim ishlatmagan qismini omborga qaytardi: xodimniki kamayadi, umumiy ombor ko'payadi.
--  Xodim qoldig'idan ortiq sarf yoki qaytarish — rad (P0469). Qoldiq hech qachon manfiy bo'lmaydi (CHECK).
--  Kim nima qila oladi (bazada, app.staff_stock_move ichida):
--    berish va qaytarish — 'inventory.manage' (direktor, administrator, omborchi);
--    sarf — xodimning o'zi faqat o'z qoldig'idan, yoki 'inventory.manage' bor kishi istalgan xodim nomidan.
--  Ko'rish (RLS): 'inventory.view' borlar — hammaniki; oddiy xodim — faqat o'ziniki.
--  Jadvallarga to'g'ridan-to'g'ri yozish yopiq: faqat funksiya orqali.
-- ════════════════════════════════════════════════════════════════════════════

CREATE TABLE staff_stock (
    business_id BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    member_id   BIGINT NOT NULL,
    product_id  BIGINT NOT NULL,
    qty         NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (qty >= 0),   -- hozir xodim qo'lida
    issued      NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (issued >= 0),  -- jami berilgan
    used        NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (used >= 0),    -- jami sarflangan
    returned    NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (returned >= 0),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (member_id, product_id),
    FOREIGN KEY (business_id, member_id)  REFERENCES business_members(business_id, id) ON DELETE CASCADE,
    FOREIGN KEY (business_id, product_id) REFERENCES products(business_id, id) ON DELETE CASCADE
);
CREATE INDEX ON staff_stock (business_id, product_id);

CREATE TABLE staff_stock_moves (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    business_id    BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    member_id      BIGINT NOT NULL,
    product_id     BIGINT NOT NULL,
    kind           TEXT NOT NULL CHECK (kind IN ('issue', 'usage', 'return')),
    qty            NUMERIC(12,3) NOT NULL CHECK (qty > 0),
    note           TEXT CHECK (char_length(note) <= 500),
    created_by     BIGINT REFERENCES users(id),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (business_id, member_id)  REFERENCES business_members(business_id, id) ON DELETE CASCADE,
    FOREIGN KEY (business_id, product_id) REFERENCES products(business_id, id) ON DELETE CASCADE
);
CREATE INDEX ON staff_stock_moves (business_id, member_id, created_at DESC);
CREATE INDEX ON staff_stock_moves (business_id, product_id, created_at DESC);

ALTER TABLE staff_stock ENABLE ROW LEVEL SECURITY;
ALTER TABLE staff_stock_moves ENABLE ROW LEVEL SECURITY;
CREATE POLICY superadmin_all ON staff_stock TO app_api USING (app.is_superadmin()) WITH CHECK (app.is_superadmin());
CREATE POLICY superadmin_all ON staff_stock_moves TO app_api USING (app.is_superadmin()) WITH CHECK (app.is_superadmin());
CREATE POLICY read ON staff_stock FOR SELECT TO app_api
    USING (app.has_perm(business_id, 'inventory.view') OR member_id = ANY (app.my_member_ids()));
CREATE POLICY read ON staff_stock_moves FOR SELECT TO app_api
    USING (app.has_perm(business_id, 'inventory.view') OR member_id = ANY (app.my_member_ids()));
GRANT SELECT ON staff_stock, staff_stock_moves TO app_api;          -- yozish faqat app.staff_stock_move orqali

-- O'qish uchun ko'rinishlar: tovar nomi/birligi va xodim ismi bilan. Oddiy xodim products jadvalini ko'rmaydi
-- (tannarx yopiq), shuning uchun ko'rinish egasi huquqi bilan ishlaydi va huquq filtri shu yerda qo'llanadi.
CREATE VIEW staff_stock_view WITH (security_barrier = true) AS
SELECT s.business_id, s.member_id, u.full_name AS member_name, m.title AS member_title, s.product_id,
       p.name AS product_name, p.unit, s.issued, s.used, s.returned, s.qty,
       (s.issued > 0 AND s.qty <= s.issued * 0.2) AS is_low, s.updated_at
  FROM staff_stock s
  JOIN products p         ON p.id = s.product_id
  JOIN business_members m ON m.id = s.member_id
  JOIN users u            ON u.id = m.user_id
 WHERE app.has_perm(s.business_id, 'inventory.view') OR s.member_id = ANY (app.my_member_ids());

CREATE VIEW staff_stock_moves_view WITH (security_barrier = true) AS
SELECT x.id, x.business_id, x.member_id, mu.full_name AS member_name, x.product_id, p.name AS product_name, p.unit,
       x.kind, x.qty, x.note, cu.full_name AS created_by_name, x.created_at
  FROM staff_stock_moves x
  JOIN products p         ON p.id = x.product_id
  JOIN business_members m ON m.id = x.member_id
  JOIN users mu           ON mu.id = m.user_id
  LEFT JOIN users cu      ON cu.id = x.created_by
 WHERE app.has_perm(x.business_id, 'inventory.view') OR x.member_id = ANY (app.my_member_ids());

REVOKE ALL ON staff_stock_view, staff_stock_moves_view FROM PUBLIC;
GRANT SELECT ON staff_stock_view, staff_stock_moves_view TO app_api;


-- Avval ombordan "xodimga berildi" deb yozilganlar (agar bo'lsa) xodim qoldig'iga o'tkaziladi
INSERT INTO staff_stock (business_id, member_id, product_id, qty, issued)
SELECT business_id, member_id, product_id, sum(-qty), sum(-qty)
  FROM stock_movements WHERE type = 'to_staff' AND member_id IS NOT NULL
 GROUP BY business_id, member_id, product_id;
INSERT INTO staff_stock_moves (business_id, member_id, product_id, kind, qty, note, created_by, created_at)
SELECT business_id, member_id, product_id, 'issue', -qty, note, created_by, created_at
  FROM stock_movements WHERE type = 'to_staff' AND member_id IS NOT NULL;


CREATE FUNCTION app.staff_stock_move(p_business BIGINT, p_member BIGINT, p_product BIGINT, p_kind TEXT,
                                     p_qty NUMERIC, p_note TEXT DEFAULT NULL) RETURNS NUMERIC
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_manage BOOLEAN := app.has_perm(p_business, 'inventory.manage');
    v_have   NUMERIC(12,3);
    v_name   TEXT;
    v_note   TEXT := nullif(btrim(coalesce(p_note, '')), '');
BEGIN
    IF p_kind NOT IN ('issue', 'usage', 'return') OR p_qty IS NULL OR p_qty <= 0 OR p_qty > 1000000 THEN
        RAISE EXCEPTION 'invalid_value' USING ERRCODE = '22P02';
    END IF;
    -- Huquq: berish/qaytarish — boshqaruvchi; sarf — boshqaruvchi yoki xodimning o'zi
    IF NOT (v_manage OR (p_kind = 'usage' AND p_member = app.my_member_in(p_business))) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    IF NOT app.is_superadmin()
       AND NOT (app.module_enabled(p_business, 'inventory') AND app.business_operational(p_business)) THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    -- Xodim va tovar shu muassasaniki bo'lishi shart
    SELECT u.full_name INTO v_name FROM business_members m JOIN users u ON u.id = m.user_id
     WHERE m.id = p_member AND m.business_id = p_business AND m.is_active;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    PERFORM 1 FROM products WHERE id = p_product AND business_id = p_business;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;

    INSERT INTO staff_stock (business_id, member_id, product_id) VALUES (p_business, p_member, p_product)
    ON CONFLICT (member_id, product_id) DO NOTHING;
    SELECT qty INTO v_have FROM staff_stock WHERE member_id = p_member AND product_id = p_product FOR UPDATE;

    IF p_kind IN ('usage', 'return') AND p_qty > v_have THEN
        RAISE EXCEPTION 'insufficient_staff_stock' USING ERRCODE = 'P0469';
    END IF;

    IF p_kind = 'issue' THEN
        -- Umumiy ombordan chiqim: yetarli bo'lmasa yoki tovar yashirilgan bo'lsa 014 dagi trigger rad etadi
        INSERT INTO stock_movements (business_id, product_id, type, qty, member_id, note)
        VALUES (p_business, p_product, 'to_staff', -p_qty, p_member, coalesce(v_note, v_name));
        UPDATE staff_stock SET qty = qty + p_qty, issued = issued + p_qty, updated_at = now()
         WHERE member_id = p_member AND product_id = p_product;
    ELSIF p_kind = 'return' THEN
        INSERT INTO stock_movements (business_id, product_id, type, qty, member_id, note)
        VALUES (p_business, p_product, 'adjustment', p_qty, p_member,
                'Xodimdan qaytdi: ' || v_name || coalesce(' — ' || v_note, ''));
        UPDATE staff_stock SET qty = qty - p_qty, returned = returned + p_qty, updated_at = now()
         WHERE member_id = p_member AND product_id = p_product;
    ELSE
        UPDATE staff_stock SET qty = qty - p_qty, used = used + p_qty, updated_at = now()
         WHERE member_id = p_member AND product_id = p_product;
    END IF;

    INSERT INTO staff_stock_moves (business_id, member_id, product_id, kind, qty, note, created_by)
    VALUES (p_business, p_member, p_product, p_kind, p_qty, v_note, app.uid());
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (p_business, app.uid(), 'staff_stock_' || p_kind, 'product', p_product,
            jsonb_build_object('member_id', p_member, 'qty', p_qty));

    RETURN (SELECT qty FROM staff_stock WHERE member_id = p_member AND product_id = p_product);
END $$;

REVOKE ALL ON FUNCTION app.staff_stock_move(BIGINT, BIGINT, BIGINT, TEXT, NUMERIC, TEXT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.staff_stock_move(BIGINT, BIGINT, BIGINT, TEXT, NUMERIC, TEXT) TO app_api;
