-- 097: direktor parolini o'zi qo'ysa yoki almashtirsa ham, u Super Admin'ga ko'rinadi (egasi qarori 2026-12-16, A varianti).
-- 091 dagi "parolning o'zi hech qayerga yozilmaydi" qoidasi DIREKTORGA endi tegishli emas. Mijoz, xodim va Super Admin
-- o'zi qo'ygan parol avvalgidek saqlanmaydi. Direktorga parol qo'yish oynasida ogohlantirish chiqadi.
--
-- Saqlash: AES-GCM (kalit faqat API muhitida, bazada emas), shifr foydalanuvchiga bog'langan (AAD).
-- app_api bu ustunni o'qiy olmaydi (users da ustun bo'yicha GRANT, sql/020) — faqat app.owner_password() orqali:
-- faqat Super Admin, faqat muassasa direktori, har ko'rish jurnalga yoziladi.
ALTER TABLE users ADD COLUMN owner_password_enc TEXT CHECK (char_length(owner_password_enc) <= 400);

-- Parol boshqa yo'l bilan o'zgarsa (Super Admin yangisini berdi, parol olib tashlandi) — eski nusxa qolmaydi.
-- Yangi nusxani auth xizmati parol yozilgan tranzaksiyaning o'zida alohida UPDATE bilan qo'yadi.
CREATE FUNCTION app.clear_owner_password() RETURNS trigger
LANGUAGE plpgsql SET search_path = public, pg_temp AS $$
BEGIN
    IF NEW.password_hash IS NULL THEN
        NEW.owner_password_enc := NULL;
    ELSIF NEW.password_hash IS DISTINCT FROM OLD.password_hash
          AND NEW.owner_password_enc IS NOT DISTINCT FROM OLD.owner_password_enc THEN
        NEW.owner_password_enc := NULL;
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER users_clear_owner_password BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION app.clear_owner_password();

CREATE FUNCTION app.owner_password(p_business BIGINT, p_member BIGINT, OUT o_enc TEXT, OUT o_user BIGINT)
LANGUAGE plpgsql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
BEGIN
    IF NOT app.is_superadmin() THEN
        RAISE EXCEPTION 'permission_denied' USING ERRCODE = '42501';
    END IF;
    SELECT u.owner_password_enc, u.id INTO o_enc, o_user
      FROM business_members m JOIN users u ON u.id = m.user_id
     WHERE m.id = p_member AND m.business_id = p_business AND m.role = 'owner';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'not_found' USING ERRCODE = 'P0002';
    END IF;
    IF o_enc IS NOT NULL THEN
        INSERT INTO audit_logs (business_id, user_id, action, entity_type, entity_id)
        VALUES (p_business, app.uid(), 'password_viewed', 'member', p_member);
    END IF;
END $$;

REVOKE ALL ON FUNCTION app.owner_password(BIGINT, BIGINT) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.owner_password(BIGINT, BIGINT) TO app_api;
