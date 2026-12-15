-- Mijoz bronni boshlanishidan kamida 10 daqiqa oldin bekor qiladi (TZ 2026-12-15).
--
-- Avval mijoz (ilova, budilnikdagi "Bormayman") bron boshlanish soniyasigacha bekor qila olardi. Endi: 10:30 dagi
-- bron 10:20 gacha (10:20:00 dan boshlab yopiq), undan keyin — P0478 "cancel_too_late" (muassasaga qo'ng'iroq
-- qilish taklif etiladi). Muassasa tomoni (appointments.manage, o'z broniga appointments.manage_own — sql/094)
-- avvalgidek bron boshlangunicha bekor qiladi: mijoz telefon qilib aytsa, qabulxona yopadi.
-- Bekor qilingan bron EXCLUDE cheklovidan chiqadi — o'sha vaqt app.available_slots da darhol bo'sh ko'rinadi.

CREATE OR REPLACE FUNCTION app.client_cancel_cutoff() RETURNS INTERVAL
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '10 minutes' $$;

CREATE OR REPLACE FUNCTION app.cancel_appointment(p_id BIGINT, p_reason TEXT DEFAULT NULL) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v       appointments%ROWTYPE;
    v_staff BOOLEAN;
BEGIN
    SELECT * INTO v FROM appointments WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    v_staff := app.has_perm(v.business_id, 'appointments.manage')
            OR (v.member_id = ANY (app.my_member_ids()) AND app.has_perm(v.business_id, 'appointments.manage_own'));
    IF NOT (v_staff OR v.client_id = ANY (app.my_client_ids())) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF v.status NOT IN ('pending', 'confirmed') OR v.starts_at <= now() THEN
        RAISE EXCEPTION 'not_changeable' USING ERRCODE = 'P0409';
    END IF;
    IF NOT v_staff AND v.starts_at - app.client_cancel_cutoff() <= now() THEN
        RAISE EXCEPTION 'cancel_too_late' USING ERRCODE = 'P0478';
    END IF;

    UPDATE appointments SET status = 'cancelled', cancel_reason = p_reason, updated_at = now() WHERE id = p_id;

    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v.business_id, app.uid(), 'cancel', 'appointment', p_id, jsonb_build_object('reason', p_reason));
END $$;
