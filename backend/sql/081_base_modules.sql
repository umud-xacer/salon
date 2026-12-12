-- Asosiy modullar barcha yo'nalishlarda bir xil (kosmetologiya, stomatologiya, LOR, SPA = sartaroshxona).
--
-- Super Admin yaratgan muassasada standart bo'yicha faqat "booking" yoqilardi, o'zi ro'yxatdan o'tganda esa
-- (sql/070) booking + finance + inventory + payroll + reviews. Natijada ba'zi direktorlarda Kassa, Xarajatlar,
-- Hisobotlar, Ombor va Oylik menyuda yo'q edi.
--
-- Faqat UMUMAN sozlanmagan modul yoqiladi:
--   * Super Admin ataylab o'chirgani (enabled = false) va muddati tugagani o'zgarmaydi — qatori bor;
--   * narx qo'yilgan (pullik) modul bepul berilmaydi — Obuna sahifasidan olinadi;
--   * tarif orqali yoqilgani ham o'zgarmaydi.
WITH added AS (
    INSERT INTO business_modules (business_id, module_code, enabled)
    SELECT b.id, m.code, TRUE
      FROM businesses b
     CROSS JOIN modules m
      LEFT JOIN module_prices mp ON mp.module_code = m.code
     WHERE m.code IN ('booking', 'finance', 'inventory', 'payroll', 'reviews')
       AND coalesce(mp.monthly_fee, 0) = 0
       AND NOT app.module_enabled(b.id, m.code)
    ON CONFLICT (business_id, module_code) DO NOTHING
    RETURNING business_id, module_code
)
INSERT INTO audit_logs (business_id, action, entity_type, changes)
SELECT business_id, 'toggle', 'module',
       jsonb_build_object('by', 'migration_081', 'enabled', TRUE, 'modules', jsonb_agg(module_code ORDER BY module_code))
  FROM added GROUP BY business_id;
