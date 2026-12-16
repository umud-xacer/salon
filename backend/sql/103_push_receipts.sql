-- ════════════════════════════════════════════════════════════════════════════
--  Expo push receipts: o'lik tokenlarni to'liq tozalash
--  Expo yuborishda faqat "ticket" beradi; telefon (FCM/APNs) tokenni rad etgani keyinroq "receipt"da chiqadi
--  (DeviceNotRegistered). Worker ticket id'larini shu yerga yozadi, ~15 daqiqadan so'ng receipt'ni so'raydi
--  va o'lik tokenni device_tokens'dan o'chiradi. Expo receipt'larni 24 soat saqlaydi — eskisi tashlanadi.
--  Jadval faqat worker funksiyalari orqali: app_api/foydalanuvchi ko'rmaydi va yozolmaydi (RLS, siyosat yo'q).
-- ════════════════════════════════════════════════════════════════════════════
CREATE TABLE push_receipts (
    ticket_id  TEXT PRIMARY KEY CHECK (length(ticket_id) BETWEEN 1 AND 200),
    token      TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX push_receipts_created_idx ON push_receipts (created_at);
ALTER TABLE push_receipts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON push_receipts FROM PUBLIC;

CREATE FUNCTION app.push_receipts_save(p_ids TEXT[], p_tokens TEXT[]) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    INSERT INTO push_receipts (ticket_id, token)
    SELECT i, t FROM unnest(p_ids, p_tokens) AS x(i, t) WHERE i IS NOT NULL AND t IS NOT NULL
    ON CONFLICT DO NOTHING
$$;

-- Tekshirish vaqti kelganlar (Expo tavsiyasi: kamida 15 daqiqa kutish); bir so'rovda ko'pi bilan 1000 id
CREATE FUNCTION app.push_receipts_due(p_limit INTEGER) RETURNS TABLE (ticket_id TEXT, token TEXT)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT r.ticket_id, r.token FROM push_receipts r
     WHERE r.created_at < now() - interval '15 minutes'
     ORDER BY r.created_at LIMIT least(greatest(p_limit, 1), 1000)
$$;

-- Tekshirilganlar o'chadi, o'lik tokenlar device_tokens'dan; 24 soatdan eskisi (receipt yo'qoladi) ham tashlanadi
CREATE FUNCTION app.push_receipts_done(p_ids TEXT[], p_dead_tokens TEXT[]) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    DELETE FROM device_tokens WHERE token = ANY (p_dead_tokens);
    DELETE FROM push_receipts WHERE ticket_id = ANY (p_ids) OR created_at < now() - interval '1 day';
END $$;

REVOKE ALL ON FUNCTION app.push_receipts_save(TEXT[], TEXT[]), app.push_receipts_due(INTEGER),
                       app.push_receipts_done(TEXT[], TEXT[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.push_receipts_save(TEXT[], TEXT[]), app.push_receipts_due(INTEGER),
                          app.push_receipts_done(TEXT[], TEXT[]) TO app_worker;
