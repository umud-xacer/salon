-- Xodim o'z bronini bekor qila oladi (2026-12-15, TZ "Tasdiqlash / Telefon qilish / Bekor qilish").
-- Ikkinchi qism (pastda): tasdiq kutayotgan o'z bronining mijoziga qo'ng'iroq qilish.
--
-- Avval bronni faqat mijozning o'zi yoki 'appointments.manage' egasi (direktor, qabulxona) bekor qilardi. Endi bron
-- biriktirilgan xodim ham o'z bronini bekor qila oladi: mijozga qo'ng'iroq qilib, kelmasligini bilsa. Shart — direktor
-- undan "appointments.manage_own" huquqini olib qo'ymagan bo'lsin (veb-paneldagi "Tasdiqlash" qoidasi bilan bir xil).
-- Boshqa xodimning broni, boshlangan yoki o'tib ketgan bron — avvalgidek yopiq. Ishdan bo'shagan xodim
-- (is_active = false) app.my_member_ids() ga kirmaydi. Mijozga "Bron bekor qilindi" xabari avvalgi trigger orqali boradi.
-- Ruxsatlar CREATE OR REPLACE'da saqlanadi.

CREATE OR REPLACE FUNCTION app.cancel_appointment(p_id BIGINT, p_reason TEXT DEFAULT NULL) RETURNS VOID
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v appointments%ROWTYPE;
BEGIN
    SELECT * INTO v FROM appointments WHERE id = p_id FOR UPDATE;
    IF NOT FOUND OR NOT (v.client_id = ANY (app.my_client_ids())
                         OR (v.member_id = ANY (app.my_member_ids())
                             AND app.has_perm(v.business_id, 'appointments.manage_own'))
                         OR app.has_perm(v.business_id, 'appointments.manage')) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF v.status NOT IN ('pending', 'confirmed') OR v.starts_at <= now() THEN
        RAISE EXCEPTION 'not_changeable' USING ERRCODE = 'P0409';
    END IF;

    UPDATE appointments SET status = 'cancelled', cancel_reason = p_reason, updated_at = now() WHERE id = p_id;

    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id, changes)
    VALUES (v.business_id, app.uid(), 'cancel', 'appointment', p_id, jsonb_build_object('reason', p_reason));
END $$;

-- Bekor qilish sabablari ro'yxati: o'z bronini bekor qila oladigan xodim ham o'qiydi (veb-paneldagi sabab tanlash).
-- Ro'yxatni o'zgartirish — avvalgidek faqat 'business.manage'.
DROP POLICY read ON cancel_reasons;
CREATE POLICY read ON cancel_reasons FOR SELECT TO app_api
    USING (app.has_perm(business_id, 'appointments.manage') OR app.has_perm(business_id, 'appointments.manage_own')
           OR app.has_perm(business_id, 'business.manage'));

-- "Telefon qilish": usta tasdiq kutayotgan O'Z bronining mijoziga qo'ng'iroq qilib, keyin tasdiqlaydi yoki bekor
-- qiladi. Avval raqam faqat ochiq ogohlantirish bo'yicha berilardi (006, 072) — u qoida qoladi, yangisi qo'shiladi:
-- bron 'pending', vaqti hali kelmagan va shu xodimniki (direktor "o'z bronlari" huquqini olmagan). Mijozlar bazasi
-- ustaga baribir yopiq; har bir ko'rish avvalgidek auditda.
CREATE OR REPLACE FUNCTION app.client_contact(p_id BIGINT) RETURNS TEXT
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
    v       appointments%ROWTYPE;
    v_phone TEXT;
BEGIN
    SELECT * INTO v FROM appointments WHERE id = p_id;
    IF NOT FOUND OR NOT (v.member_id = ANY (app.my_member_ids()) OR app.has_perm(v.business_id, 'appointments.manage')) THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF NOT (
           -- 072 dagi qoida o'zgarishsiz: ochiq ogohlantirish (eslatmaga javob yo'q yoki tasdiq kuzatuvi)
           (v.status IN ('pending', 'confirmed') AND v.ends_at > now()
            AND NOT EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = p_id AND r.confirmed_at IS NOT NULL)
            AND (EXISTS (SELECT 1 FROM appointment_reminders r WHERE r.appointment_id = p_id AND r.alerted_at IS NOT NULL)
                 OR EXISTS (SELECT 1 FROM appointment_confirm_followups f
                             WHERE f.appointment_id = p_id AND f.alerted_at IS NOT NULL AND f.outcome <> 'skipped')))
           -- 094: tasdiq kutayotgan o'z broni
        OR (v.status = 'pending' AND v.starts_at > now()
            AND (app.has_perm(v.business_id, 'appointments.manage')
                 OR (v.member_id = ANY (app.my_member_ids()) AND app.has_perm(v.business_id, 'appointments.manage_own'))))
    ) THEN
        RAISE EXCEPTION 'no_open_alert' USING ERRCODE = '42501';
    END IF;

    SELECT phone INTO v_phone FROM business_clients WHERE id = v.client_id;
    INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id)
    VALUES (v.business_id, app.uid(), 'view_phone', 'appointment', p_id);
    RETURN v_phone;
END $$;
