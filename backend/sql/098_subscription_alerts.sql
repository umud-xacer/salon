-- 098: obuna tugashi Super Admin'ga bildiriladi (2026-12-16). Sabab: 13 ta muassasa 15-dekabrda jim yashirilib,
-- xaritada "faqat 6 ta" qolgan va buni hech kim bilmagan.
--   'soon'    — 3 kun ichida tugaydi (hali ko'rinib turibdi)
--   'expired' — tugadi, muassasa ilova/sayt/xaritadan yashirildi (oxirgi 7 kun ichida tugaganlar)
-- Sinovdagi (business_signups pending/trial) muassasalarni trial_watch kuzatadi — bu yerga kirmaydi.
-- Bir xil (muassasa, muddat, bosqich) bir marta yuboriladi; muddat uzaytirilsa yangi muddat uchun yana.
CREATE TABLE subscription_alerts (
    business_id BIGINT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    ends_at     TIMESTAMPTZ NOT NULL,
    stage       VARCHAR(8) NOT NULL CHECK (stage IN ('soon', 'expired')),
    sent_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (business_id, ends_at, stage)
);
-- Faqat SECURITY DEFINER funksiyalar orqali: API va worker rollari jadvalni to'g'ridan-to'g'ri ko'rmaydi
ALTER TABLE subscription_alerts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON subscription_alerts FROM PUBLIC;

-- Yuborilishi kerak bo'lganlar (hali belgilanmagan). Worker yubora olsa — app.subscription_alerts_sent().
CREATE FUNCTION app.subscription_alerts_due()
RETURNS TABLE (business_id BIGINT, name TEXT, ends_at TIMESTAMPTZ, stage TEXT, owner_phone TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT b.id, b.name || coalesce(' · ' || b.branch_name, ''), b.subscription_ends_at,
           CASE WHEN b.subscription_ends_at <= now() THEN 'expired' ELSE 'soon' END,
           (SELECT u.phone FROM business_members m JOIN users u ON u.id = m.user_id
             WHERE m.business_id = b.id AND m.role = 'owner' AND m.is_active ORDER BY m.id LIMIT 1)
      FROM businesses b
     WHERE b.status = 'active' AND b.subscription_ends_at IS NOT NULL
       AND b.subscription_ends_at BETWEEN now() - interval '7 days' AND now() + interval '3 days'
       AND NOT EXISTS (SELECT 1 FROM business_signups s WHERE s.business_id = b.id AND s.status IN ('pending', 'trial'))
       AND NOT EXISTS (SELECT 1 FROM subscription_alerts a WHERE a.business_id = b.id AND a.ends_at = b.subscription_ends_at
                          AND a.stage = CASE WHEN b.subscription_ends_at <= now() THEN 'expired' ELSE 'soon' END)
     ORDER BY b.subscription_ends_at, b.id
$$;

CREATE FUNCTION app.subscription_alerts_sent(p_business BIGINT[], p_ends TIMESTAMPTZ[], p_stage TEXT[]) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    INSERT INTO subscription_alerts (business_id, ends_at, stage)
    SELECT * FROM unnest(p_business, p_ends, p_stage) ON CONFLICT DO NOTHING
$$;

-- Botga ulangan va hozir ham Super Admin raqami bo'lgan chatlar (sql/093 dagi qoida bilan bir xil)
CREATE FUNCTION app.superadmin_bot_chats(p_extra TEXT[]) RETURNS TABLE (chat_id BIGINT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT a.chat_id FROM superadmin_bot_admins a
     WHERE a.chat_id IS NOT NULL AND app.superadmin_bot_owner(a.phone, p_extra) IS NOT NULL
$$;

REVOKE ALL ON FUNCTION app.subscription_alerts_due(), app.subscription_alerts_sent(BIGINT[], TIMESTAMPTZ[], TEXT[]),
                       app.superadmin_bot_chats(TEXT[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.subscription_alerts_due(), app.subscription_alerts_sent(BIGINT[], TIMESTAMPTZ[], TEXT[]),
                          app.superadmin_bot_chats(TEXT[]) TO app_worker;

-- ─── Kirish qoldiqlarini tozalash (diagnostika 2026-12-16: 779 eskirgan token, 14 eski SMS kod) ──────────────────
-- Token: muddati 30 kundan oldin tugaganlar (yangilari qayta ishlatish aniqlanishi uchun qoladi).
-- SMS kod: 2 kundan eskilari (soatlik/kunlik cheklov oxirgi 24 soatga qaraydi).
CREATE FUNCTION app.purge_auth_leftovers() RETURNS INTEGER
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH t AS (DELETE FROM refresh_tokens WHERE expires_at < now() - interval '30 days' RETURNING 1),
         o AS (DELETE FROM otp_codes WHERE created_at < now() - interval '2 days' RETURNING 1)
    SELECT ((SELECT count(*) FROM t) + (SELECT count(*) FROM o))::int
$$;
REVOKE ALL ON FUNCTION app.purge_auth_leftovers() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.purge_auth_leftovers() TO app_worker;
