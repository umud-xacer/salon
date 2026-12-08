-- "Yuz chistkasi va parvarishi" (yuz cheskalari, kosmetologik yuz xizmatlari) yo'nalishi (TZ 2026-12-08).
--   Ish tartibi — salon: xodim "Kosmetolog", mijoz bron qiladi. Tartib: go'zallik salonidan keyin (2-o'rin),
--   qolgan yo'nalishlar bir pog'ona suriladi — hech biri yashirilmaydi, is_active o'zgarmaydi.
--   14 tavsiya xizmat 4 bo'limda, UZ + RU (036 dagi format: name_ru, category_ru). Narx va vaqt taxminiy —
--   direktor panelda o'zgartiradi.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM business_categories WHERE slug = 'face_care') THEN
        UPDATE business_categories SET sort_order = sort_order + 1 WHERE sort_order >= 2;
        INSERT INTO business_categories (slug, name_uz, name_ru, icon, sort_order, kind, opens_at, closes_at)
        VALUES ('face_care', 'Yuz chistkasi va parvarishi', 'Чистка и уход за лицом', 'face', 2, 'salon', '09:00', '20:00');
    END IF;
END $$;

UPDATE business_categories SET staff_word = 'Kosmetolog',
       staff_titles = '["Kosmetolog", "Kosmetolog-estetist", "Dermatokosmetolog", "Yuz massaji ustasi"]',
       service_presets = '[
    {"name": "Mexanik yuz tozalash", "name_ru": "Механическая чистка лица", "duration_min": 60, "price": 200000, "category": "Yuz tozalash", "category_ru": "Чистка лица"},
    {"name": "Ultratovushli yuz tozalash", "name_ru": "Ультразвуковая чистка лица", "duration_min": 45, "price": 180000, "category": "Yuz tozalash", "category_ru": "Чистка лица"},
    {"name": "Kombinatsiyalangan yuz tozalash", "name_ru": "Комбинированная чистка лица", "duration_min": 90, "price": 280000, "category": "Yuz tozalash", "category_ru": "Чистка лица"},
    {"name": "Atravmatik (yumshoq) yuz tozalash", "name_ru": "Атравматическая чистка лица", "duration_min": 60, "price": 220000, "category": "Yuz tozalash", "category_ru": "Чистка лица"},
    {"name": "Gidropiling (apparatli tozalash)", "name_ru": "Гидропилинг (аппаратная чистка)", "duration_min": 60, "price": 350000, "category": "Yuz tozalash", "category_ru": "Чистка лица"},
    {"name": "Kimyoviy piling", "name_ru": "Химический пилинг", "duration_min": 45, "price": 250000, "category": "Pilinglar", "category_ru": "Пилинги"},
    {"name": "Karbon piling", "name_ru": "Карбоновый пилинг", "duration_min": 45, "price": 300000, "category": "Pilinglar", "category_ru": "Пилинги"},
    {"name": "Enzim piling", "name_ru": "Энзимный пилинг", "duration_min": 30, "price": 150000, "category": "Pilinglar", "category_ru": "Пилинги"},
    {"name": "Namlantiruvchi yuz parvarishi", "name_ru": "Увлажняющий уход за лицом", "duration_min": 60, "price": 200000, "category": "Parvarish va massaj", "category_ru": "Уход и массаж"},
    {"name": "Husnbuzar (akne) terisi uchun parvarish", "name_ru": "Уход для проблемной кожи (акне)", "duration_min": 60, "price": 230000, "category": "Parvarish va massaj", "category_ru": "Уход и массаж"},
    {"name": "Alginat niqob", "name_ru": "Альгинатная маска", "duration_min": 30, "price": 100000, "category": "Parvarish va massaj", "category_ru": "Уход и массаж"},
    {"name": "Yuz massaji", "name_ru": "Массаж лица", "duration_min": 30, "price": 150000, "category": "Parvarish va massaj", "category_ru": "Уход и массаж"},
    {"name": "Darsonvalizatsiya", "name_ru": "Дарсонвализация", "duration_min": 20, "price": 80000, "category": "Parvarish va massaj", "category_ru": "Уход и массаж"},
    {"name": "Kosmetolog maslahati va teri tahlili", "name_ru": "Консультация косметолога и анализ кожи", "duration_min": 20, "price": 50000, "category": "Konsultatsiya", "category_ru": "Консультация"}
]'
 WHERE slug = 'face_care';
