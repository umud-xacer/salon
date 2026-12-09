-- ════════════════════════════════════════════════════════════════════════════
--  30 daqiqalik "Mijoz tasdiqlamadi" eslatmasi: SMS o'rniga Telegram (TZ 2026-12-09)
--
--  072 dagi oqim o'zgarmaydi (mutaxassis tasdiqlaydi -> mijozga "Borasizmi?" -> 30 daqiqa -> ilova/panel
--  ogohlantirishi). Faqat tashqi kanal almashdi: mutaxassisga SMS emas, Telegram bot xabari — agar u
--  Telegram'ini ulagan bo'lsa (user_identities.provider = 'telegram', bot orqali o'z raqamini tasdiqlagan).
--  Ulanmagan yoki yuborilmagan bo'lsa ham ilova/panel ogohlantirishi baribir yoziladi (claim_unconfirmed ichida).
--  Barcha yo'nalishlar uchun bir xil: mantiq muassasa turiga qaramaydi.
-- ════════════════════════════════════════════════════════════════════════════

ALTER TABLE appointment_confirm_followups DROP CONSTRAINT appointment_confirm_followups_outcome_check;
ALTER TABLE appointment_confirm_followups ADD CONSTRAINT appointment_confirm_followups_outcome_check
    CHECK (outcome IN ('pending_tg', 'tg_sent', 'tg_failed', 'no_telegram', 'telegram_off', 'skipped',
                       -- 072 davridan qolgan qiymatlar (eski yozuvlar uchun)
                       'pending_sms', 'sms_sent', 'sms_failed', 'sms_disabled', 'no_phone'));

-- Qaytariladigan ustunlar o'zgardi (telefon o'rniga Telegram chat_id) — funksiya qayta yaratiladi
DROP FUNCTION app.claim_unconfirmed(INTEGER);

-- Muddati o'tgan bitta kuzatuvni Telegram'dan OLDIN alohida tranzaksiyada egallaydi: worker yiqilsa ham
-- xabar ikkinchi marta ketmaydi. Ilova/panel ogohlantirishi shu yerda yoziladi — Telegram'ga bog'liq emas.
CREATE FUNCTION app.claim_unconfirmed(p_wait_min INTEGER)
RETURNS TABLE (appointment_id BIGINT, master_chat_id BIGINT, client_name TEXT, client_phone TEXT, slot_time TEXT,
               business_name TEXT)
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    WITH due AS (
        SELECT f.appointment_id
          FROM appointment_confirm_followups f
          JOIN appointments a ON a.id = f.appointment_id
         WHERE f.alerted_at IS NULL
           AND f.notified_at + make_interval(mins => p_wait_min) <= now()
           AND a.status = 'confirmed' AND a.starts_at = f.starts_at AND a.starts_at > now()
           AND NOT EXISTS (SELECT 1 FROM appointment_reminders r
                            WHERE r.appointment_id = a.id AND r.confirmed_at IS NOT NULL)
         ORDER BY f.notified_at
         LIMIT 1
           FOR UPDATE OF f SKIP LOCKED
    ), claimed AS (
        UPDATE appointment_confirm_followups f SET alerted_at = now(), outcome = 'pending_tg'
          FROM due WHERE f.appointment_id = due.appointment_id
        RETURNING f.appointment_id
    ), targets AS (
        -- Mutaxassis o'zi + bronlarni boshqaradiganlar (qabulxona, direktor); bir kishi ikki marta olmaydi
        SELECT DISTINCT c.appointment_id, m.user_id
          FROM claimed c
          JOIN appointments a     ON a.id = c.appointment_id
          JOIN business_members m ON m.business_id = a.business_id AND m.is_active
         WHERE m.id = a.member_id OR app.member_has_perm(m.id, 'appointments.manage')
    ), notified AS (
        INSERT INTO notifications (user_id, business_id, type, title, body, data)
        SELECT t.user_id, a.business_id, 'attendance_alert', 'Mijoz tasdiqlamadi',
               coalesce(nullif(btrim(cl.full_name), ''), 'Mijoz') || ', '
                   || to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI')
                   || ': mijoz bron tasdiqlanganidan keyin ' || p_wait_min
                   || ' daqiqa ichida javob bermadi. Telefon qilib bog''laning',
               jsonb_build_object('appointment_id', a.id, 'action', 'call_client', 'client_name', cl.full_name,
                                  'starts_at', a.starts_at, 'master', mu.full_name, 'reason', 'not_confirmed')
          FROM targets t
          JOIN appointments a      ON a.id = t.appointment_id
          JOIN business_clients cl ON cl.id = a.client_id
          JOIN businesses b        ON b.id = a.business_id
          JOIN business_members am ON am.id = a.member_id
          JOIN users mu            ON mu.id = am.user_id
        RETURNING 1
    )
    SELECT c.appointment_id,
           CASE WHEN mu.status = 'active' THEN
               (SELECT i.chat_id FROM user_identities i
                 WHERE i.user_id = mu.id AND i.provider = 'telegram' AND i.chat_id IS NOT NULL
                 ORDER BY i.id LIMIT 1) END,
           nullif(btrim(cl.full_name), '')::text, cl.phone::text,
           to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI'), b.name::text
      FROM claimed c
      JOIN appointments a      ON a.id = c.appointment_id
      JOIN business_clients cl ON cl.id = a.client_id
      JOIN businesses b        ON b.id = a.business_id
      JOIN business_members am ON am.id = a.member_id
      JOIN users mu            ON mu.id = am.user_id
$$;                                                      -- 'notified' CTE o'qilmasa ham bajariladi (PostgreSQL)

-- Natija. Raqam Telegram orqali mutaxassisga berilgani auditga yoziladi (app.client_contact kabi)
CREATE OR REPLACE FUNCTION app.finish_unconfirmed(p_id BIGINT, p_outcome TEXT) RETURNS VOID
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    UPDATE appointment_confirm_followups SET outcome = p_outcome
     WHERE appointment_id = p_id AND outcome IN ('pending_tg', 'pending_sms');
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    SELECT a.business_id, m.user_id, 'telegram_phone', 'appointment', a.id, jsonb_build_object('reason', 'not_confirmed')
      FROM appointments a JOIN business_members m ON m.id = a.member_id
     WHERE a.id = p_id AND p_outcome = 'tg_sent';
$$;

REVOKE ALL ON FUNCTION app.claim_unconfirmed(INTEGER) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.claim_unconfirmed(INTEGER) TO app_worker;
