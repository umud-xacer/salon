-- Direktorning o'z paroli nusxasi bor, lekin eski "berilgan parol" izi ham qolgan (2026-12-16 topildi):
-- muassasasi o'chirilgan direktor shu parol bilan yangi ariza berdi — iz eski (o'chgan) a'zolikka bog'langan,
-- ochilmaydi, holat 'issued' bo'lib qolgani uchun Super Admin panelida "Parol saqlanmagan" chiqardi.
-- Nusxa faqat parol joriy xeshga mos kelganda yoziladi (auth_service.remember_owner_password) — demak u to'g'ri.
UPDATE users SET issued_password_enc = NULL
 WHERE owner_password_enc IS NOT NULL AND issued_password_enc IS NOT NULL;
