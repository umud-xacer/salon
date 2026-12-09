-- ════════════════════════════════════════════════════════════════════════════
--  Mijoz ilovada "Keldim" bosadi -> mutaxassis, qabulxona va direktorga "Mijoz keldi" (TZ 2026-12-09)
--
--  - Faqat bron egasi (business_clients.user_id = app.uid()); boshqaniki yoki yo'q bron — not_found.
--  - Faqat faol bron (pending/confirmed), bron boshlanishidan 60 daqiqa oldindan tugashigacha.
--  - Belgi 048 dagi bilan bir xil: appointments.checked_in_at (qabulxona/usta "Mijoz keldi" bilan umumiy).
--    Belgi allaqachon bor bo'lsa — hech narsa o'zgarmaydi va xabar QAYTA ketmaydi (takror bosish xavfsiz).
--  - Mijoz kelgan — demak "Boraman" ham: eslatma va 30 daqiqalik kuzatuv yopiladi (Telegram/ogohlantirish ketmaydi).
--  - Barcha yo'nalishlar uchun bir xil: mantiq muassasa turiga qaramaydi.
-- ════════════════════════════════════════════════════════════════════════════

CREATE FUNCTION app.client_arrived(p_id BIGINT) RETURNS BOOLEAN
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v appointments%ROWTYPE;
BEGIN
    SELECT a.* INTO v FROM appointments a JOIN business_clients c ON c.id = a.client_id
     WHERE a.id = p_id AND c.user_id = app.uid() AND app.uid() IS NOT NULL
       FOR UPDATE OF a;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0404';
    END IF;
    IF v.status NOT IN ('pending', 'confirmed') THEN
        RAISE EXCEPTION 'not_changeable' USING ERRCODE = 'P0409';
    END IF;
    IF v.checked_in_at IS NOT NULL THEN
        RETURN FALSE;                                    -- oldin bosilgan: xabar takrorlanmaydi
    END IF;
    IF now() < v.starts_at - interval '60 minutes' THEN
        RAISE EXCEPTION 'too_early' USING ERRCODE = 'P0467';
    END IF;
    IF now() >= v.ends_at THEN
        RAISE EXCEPTION 'too_late' USING ERRCODE = 'P0468';
    END IF;

    -- "Boraman" avval yoziladi: pending -> confirmed triggeri mijozga "Borasizmi?" yubormasin (072)
    INSERT INTO appointment_reminders (appointment_id, business_id, confirmed_at)
    VALUES (v.id, v.business_id, now())
    ON CONFLICT (appointment_id) DO UPDATE
        SET confirmed_at = coalesce(appointment_reminders.confirmed_at, EXCLUDED.confirmed_at);
    UPDATE appointment_confirm_followups SET alerted_at = now(), outcome = 'skipped'
     WHERE appointment_id = v.id AND alerted_at IS NULL;

    -- 048 dagi "Mijoz keldi" bilan bir xil: kelgan pending bron avtomatik bekor qilinmasin
    UPDATE appointments
       SET checked_in_at = now(),
           status        = 'confirmed',
           updated_at    = now()
     WHERE id = v.id;

    -- Mutaxassis o'zi + bronlarni boshqaradiganlar (qabulxona, administrator, direktor) — shu muassasadan
    INSERT INTO notifications (user_id, business_id, type, title, body, data)
    SELECT DISTINCT ON (m.user_id) m.user_id, a.business_id, 'client_arrived', 'Mijoz keldi',
           coalesce(nullif(btrim(cl.full_name), ''), nullif(btrim(cu.full_name), ''), 'Mijoz') || ' keldi · '
               || to_char(a.starts_at AT TIME ZONE b.timezone, 'DD.MM HH24:MI')
               || coalesce(' · ' || nullif((SELECT string_agg(x.service_name, ', ' ORDER BY x.id)
                                              FROM appointment_services x WHERE x.appointment_id = a.id), ''), '')
               || CASE WHEN m.id <> a.member_id THEN ' · ' || mu.full_name ELSE '' END,
           jsonb_build_object('appointment_id', a.id, 'action', 'client_arrived', 'client_name', coalesce(nullif(btrim(cl.full_name), ''), cu.full_name),
                              'starts_at', a.starts_at, 'master', mu.full_name)
      FROM appointments a
      JOIN businesses b        ON b.id = a.business_id
      JOIN business_clients cl ON cl.id = a.client_id
      LEFT JOIN users cu       ON cu.id = cl.user_id     -- kartada ism bo'lmasa — ilova profilidagi ism
      JOIN business_members am ON am.id = a.member_id
      JOIN users mu            ON mu.id = am.user_id
      JOIN business_members m  ON m.business_id = a.business_id AND m.is_active
     WHERE a.id = v.id
       AND (m.id = a.member_id OR app.member_has_perm(m.id, 'appointments.manage'))
     ORDER BY m.user_id, (m.id = a.member_id) DESC;

    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v.business_id, app.uid(), 'client_arrived', 'appointment', v.id, NULL);
    RETURN TRUE;
END $$;

REVOKE ALL ON FUNCTION app.client_arrived(BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.client_arrived(BIGINT) TO app_api;
