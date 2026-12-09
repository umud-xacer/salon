-- Muassasa nuqtasi faqat O'zbekiston hududida bo'lsin (taxminiy chegara: kenglik 37–46, uzunlik 55–74).
-- Sabab: masofa ham, "Yo'nalish" ham shu nuqtadan hisoblanadi — (0,0), lat/lng almashgan yoki boshqa
-- davlatdagi nuqta mijozni noto'g'ri joyga yuboradi. API sxemalari ham shu oraliqni tekshiradi;
-- bu CHECK — har qanday yo'l (superadmin, to'g'ridan-to'g'ri SQL) uchun oxirgi himoya.
ALTER TABLE businesses DROP CONSTRAINT IF EXISTS businesses_location_in_uz;
ALTER TABLE businesses ADD CONSTRAINT businesses_location_in_uz CHECK (
    location IS NULL OR (
        ST_Y(location::geometry) BETWEEN 37 AND 46
        AND ST_X(location::geometry) BETWEEN 55 AND 74
    )
);
