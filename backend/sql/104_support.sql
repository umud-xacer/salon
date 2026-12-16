-- ════════════════════════════════════════════════════════════════════════════
--  Yordam boti: murojaatlar (TZ 2026-12-16)
--  Foydalanuvchi sayt/ilovadagi botda ro'yxatda yo'q muammosini yozadi -> murojaat (ticket).
--  * Yangi murojaat Super Admin paneliga tushadi va Super Admin Telegram botiga xabar ketadi (worker).
--  * Super Admin "Tuzatildi" desa — foydalanuvchiga uzr bilan "bartaraf etildi"; "O'rinsiz" desa —
--    "qaytadan tekshirib ko'ring" javobi (kirgan foydalanuvchiga bildirishnoma + push, mehmonga — kalit orqali).
--  Xavfsizlik bazada: foydalanuvchi faqat o'z murojaatini ko'radi, Super Admin — hammasini; yozish faqat
--  funksiyalar orqali (rate-limit shu yerda); mehmon murojaati faqat o'z maxfiy kaliti (hash) bilan o'qiladi.
-- ════════════════════════════════════════════════════════════════════════════
CREATE TABLE support_tickets (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      BIGINT REFERENCES users(id) ON DELETE CASCADE,          -- NULL: kirmagan mehmon (chronix.uz)
    key_hash     TEXT UNIQUE CHECK (key_hash IS NULL OR length(key_hash) = 64),  -- mehmon kaliti (sha256 hex)
    ip_hash      TEXT CHECK (ip_hash IS NULL OR length(ip_hash) = 64),   -- rate-limit uchun; IP o'zi saqlanmaydi
    platform     VARCHAR(10) NOT NULL CHECK (platform IN ('web', 'android', 'ios', 'panel')),
    category     VARCHAR(20) NOT NULL CHECK (category IN
                   ('map', 'password', 'signup', 'push', 'booking', 'payment', 'account', 'feature', 'other')),
    screen       VARCHAR(80),
    app_version  VARCHAR(40),
    device       VARCHAR(120),
    message      TEXT NOT NULL CHECK (length(message) BETWEEN 5 AND 2000),
    contact      VARCHAR(40),                                            -- mehmon qoldirgan telefon (ixtiyoriy)
    status       VARCHAR(14) NOT NULL DEFAULT 'new'
                   CHECK (status IN ('new', 'investigating', 'fixed', 'invalid', 'closed')),
    admin_note   TEXT CHECK (admin_note IS NULL OR length(admin_note) <= 1000),  -- foydalanuvchiga boradigan izoh
    resolved_at  TIMESTAMPTZ,
    tg_sent_at   TIMESTAMPTZ,                                            -- Super Admin Telegram'iga ketdi
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (user_id IS NOT NULL OR key_hash IS NOT NULL)
);
CREATE INDEX support_tickets_user_idx ON support_tickets (user_id, created_at DESC);
CREATE INDEX support_tickets_status_idx ON support_tickets (status, created_at DESC);
CREATE INDEX support_tickets_tg_idx ON support_tickets (id) WHERE tg_sent_at IS NULL;
CREATE INDEX support_tickets_ip_idx ON support_tickets (ip_hash, created_at) WHERE ip_hash IS NOT NULL;

ALTER TABLE support_tickets ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON support_tickets FROM PUBLIC;
GRANT SELECT ON support_tickets TO app_api;
-- O'qish: o'zi yoki Super Admin. Yozish/o'zgartirish faqat quyidagi funksiyalar orqali (siyosat yo'q)
CREATE POLICY support_tickets_read ON support_tickets FOR SELECT TO app_api
    USING (user_id = app.uid() OR app.is_superadmin());

-- ─── Murojaat yaratish (rate-limit: kirgan foydalanuvchi soatiga 5, mehmon IP'si soatiga 3) ───────────────
CREATE FUNCTION app.support_create(p_platform TEXT, p_category TEXT, p_screen TEXT, p_version TEXT, p_device TEXT,
                                   p_message TEXT, p_contact TEXT, p_key_hash TEXT, p_ip_hash TEXT)
RETURNS BIGINT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v_uid BIGINT := app.uid();
    v_id  BIGINT;
BEGIN
    IF v_uid IS NULL AND (p_key_hash IS NULL OR p_ip_hash IS NULL) THEN
        RAISE EXCEPTION 'mehmon murojaati kalit va IP bilan' USING ERRCODE = '42501';
    END IF;
    IF v_uid IS NOT NULL THEN
        IF (SELECT count(*) FROM support_tickets WHERE user_id = v_uid AND created_at > now() - interval '1 hour') >= 5 THEN
            RAISE EXCEPTION 'support_rate' USING ERRCODE = 'P0429';
        END IF;
    ELSIF (SELECT count(*) FROM support_tickets WHERE ip_hash = p_ip_hash AND created_at > now() - interval '1 hour') >= 3 THEN
        RAISE EXCEPTION 'support_rate' USING ERRCODE = 'P0429';
    END IF;
    INSERT INTO support_tickets (user_id, key_hash, ip_hash, platform, category, screen, app_version, device, message, contact)
    VALUES (v_uid, CASE WHEN v_uid IS NULL THEN p_key_hash END, p_ip_hash, p_platform, p_category,
            left(nullif(btrim(p_screen), ''), 80), left(nullif(btrim(p_version), ''), 40),
            left(nullif(btrim(p_device), ''), 120), btrim(p_message),
            CASE WHEN v_uid IS NULL THEN left(nullif(btrim(p_contact), ''), 40) END)
    RETURNING id INTO v_id;
    PERFORM pg_notify('chronix_notify', 'support');            -- worker Super Admin Telegram'iga darhol yuboradi
    RETURN v_id;
END $$;

-- ─── Mehmon o'z murojaatlarini kalit(lar)i bilan ko'radi ────────────────────────────────────────────────────
CREATE FUNCTION app.support_by_keys(p_hashes TEXT[])
RETURNS TABLE (id BIGINT, category TEXT, message TEXT, status TEXT, admin_note TEXT, created_at TIMESTAMPTZ,
               resolved_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT t.id, t.category, t.message, t.status, t.admin_note, t.created_at, t.resolved_at
      FROM support_tickets t
     WHERE t.user_id IS NULL AND t.key_hash = ANY (p_hashes[1:20])
     ORDER BY t.created_at DESC
$$;

-- ─── Super Admin: holat va javob. Tuzatildi/O'rinsiz — kirgan foydalanuvchiga bildirishnoma (push ham) ──────
CREATE FUNCTION app.support_set_status(p_id BIGINT, p_status TEXT, p_note TEXT) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    t support_tickets%ROWTYPE;
    v_note TEXT := nullif(btrim(p_note), '');
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'faqat Super Admin' USING ERRCODE = '42501';
    END IF;
    IF p_status NOT IN ('new', 'investigating', 'fixed', 'invalid', 'closed') THEN
        RAISE EXCEPTION 'holat noto''g''ri' USING ERRCODE = '22023';
    END IF;
    UPDATE support_tickets
       SET status = p_status, admin_note = coalesce(v_note, admin_note), updated_at = now(),
           resolved_at = CASE WHEN p_status IN ('fixed', 'invalid', 'closed') THEN coalesce(resolved_at, now()) END
     WHERE id = p_id AND status IS DISTINCT FROM p_status
     RETURNING * INTO t;
    IF NOT FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM support_tickets WHERE id = p_id) THEN
            RAISE EXCEPTION 'murojaat topilmadi' USING ERRCODE = 'P0404';
        END IF;
        IF v_note IS NOT NULL THEN
            UPDATE support_tickets SET admin_note = v_note, updated_at = now() WHERE id = p_id;
        END IF;
        RETURN;                                                  -- holat o'zgarmadi — xabar qayta ketmaydi
    END IF;
    INSERT INTO audit_logs (user_id, action, entity_type, entity_id, changes)
    VALUES (app.uid(), 'update', 'support_ticket', t.id, jsonb_build_object('status', p_status));
    IF t.user_id IS NOT NULL AND p_status IN ('fixed', 'invalid') THEN
        INSERT INTO notifications (user_id, type, title, body, data)
        VALUES (t.user_id, 'support_reply',
                CASE p_status WHEN 'fixed' THEN 'Muammo bartaraf etildi' ELSE 'Murojaatingiz ko''rib chiqildi' END,
                CASE p_status
                     WHEN 'fixed' THEN 'Siz xabar bergan muammo tuzatildi. Noqulaylik uchun uzr so''raymiz!'
                     ELSE 'Muammo topilmadi. Iltimos, qaytadan tekshirib ko''ring.' END
                || coalesce(E'\n' || v_note, ''),
                jsonb_build_object('ticket_id', t.id, 'status', p_status));
    END IF;
END $$;

-- ─── Super Admin Telegram'i (worker) ────────────────────────────────────────────────────────────────────────
CREATE FUNCTION app.support_tg_due()
RETURNS TABLE (id BIGINT, platform TEXT, category TEXT, screen TEXT, app_version TEXT, device TEXT, message TEXT,
               who TEXT, created_at TIMESTAMPTZ)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT t.id, t.platform, t.category, t.screen, t.app_version, t.device, t.message,
           CASE WHEN u.id IS NOT NULL THEN coalesce(nullif(u.full_name, ''), 'Foydalanuvchi') || ' · ' || u.phone
                ELSE 'Mehmon' || coalesce(' · ' || t.contact, '') END,
           t.created_at
      FROM support_tickets t LEFT JOIN users u ON u.id = t.user_id
     WHERE t.tg_sent_at IS NULL AND t.created_at > now() - interval '2 days'
     ORDER BY t.id LIMIT 50
$$;

CREATE FUNCTION app.support_tg_sent(p_ids BIGINT[]) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE support_tickets SET tg_sent_at = now() WHERE id = ANY (p_ids) AND tg_sent_at IS NULL
$$;

REVOKE ALL ON FUNCTION app.support_create(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT),
                       app.support_by_keys(TEXT[]), app.support_set_status(BIGINT, TEXT, TEXT),
                       app.support_tg_due(), app.support_tg_sent(BIGINT[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.support_create(TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT),
                          app.support_by_keys(TEXT[]), app.support_set_status(BIGINT, TEXT, TEXT) TO app_api;
GRANT EXECUTE ON FUNCTION app.support_tg_due(), app.support_tg_sent(BIGINT[]) TO app_worker;
