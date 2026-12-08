# Chronix — nazorat ro'yxati (2026-12-08)

Belgilar: ✅ tekshirildi, ⚠️ kamchilik bor yoki qaror kerak, 👤 faqat egasi qiladi.
Loginlar repoda yo'q: `loyxalar/NAMUNA_KOMPANIYALAR.md` va `loyxalar/PLAY_TEST_LOGIN.md` fayllarida.

## 1. "Yuz chistkasi va parvarishi" yo'nalishi (`face_care`)
| Nima | Holat |
|---|---|
| Baza: migratsiya 0070, 2-o'rinda, `salon` turi, staff_word "Kosmetolog", 4 lavozim, 14 tavsiya xizmat (UZ/RU) | ✅ prod |
| Mobil: "Kosmetolog" katagi, filtr va qidiruvdagi chip, xaritadagi "yuz" belgisi | ✅ emulyatorda |
| Veb-panel: ro'yxatdan o'tish, Super Admin (`/superadmin/yuz-parvarishi`), tavsiya xizmatlar | ✅ |
| chronix.uz: yo'nalish katagi va muassasa sahifasi | ✅ (`/s/nafis-yuz-kosmetologiya` 200) |
| chronix.uz: yo'nalish rasmi `/img/cat-face_care.webp` | ⚠️ yo'q (404). Rasm o'rniga rangli fon va harf chiqadi. 👤 rasm berilsa `market/public/img/` ga 800×600 webp qilib qo'yiladi |
| Boshqa yo'nalishlar yashirilmagan | ✅ |

## 2. Sinov muassasasi — Nafis Yuz Kosmetologiya Kabineti (prod, id 41)
| Nima | Holat |
|---|---|
| 14 xizmat (4 bo'lim), direktor, qabulxona, 3 kosmetolog, jadval 09–20 (tanaffus 13–14) | ✅ |
| Ilovada ochiq, ertangi bo'sh vaqtlar chiqadi (18 ta) | ✅ |
| Narxlar setkasi: direktor/qabulxona 200 (42 katak), usta 403 | ✅ prod'da tekshirildi |
| Rasmlar va logotip | ⚠️ yo'q (kartochkada harf belgisi) |
| Modullar: faqat `booking`; Oylik va Moliya o'chiq | ⚠️ ataylab shunday — 3-bo'limga qarang |

## 3. "Oylik" tabini haqiqiy ma'lumot bilan tekshirish
Prod'da 2026-12-08 holatiga ko'ra birorta ham tasdiqlangan oylik yo'q (payroll 12 namunada yoqilgan, yozuvlar soni 0).
Shuning uchun Oylik tabi lokal sinov muhitida tekshirildi.

**A) Lokal (prod'ga tegmaydi)** — 2026-12-08 da shu tartibda tekshirildi:
1. Postgres.app klaster (55432) → `chronix_resp` bazasi (`scratchpad/resp_seed.py` bilan to'ldiriladi).
2. `uvicorn app.main:app --port 8001` (ENV=dev), `adb reverse tcp:8001 tcp:8001`.
3. Metro: `EXPO_PUBLIC_API_URL=http://127.0.0.1:8001 npx expo start --dev-client --port 8082`.
4. Super Admin modulni yoqadi: `PUT /superadmin/businesses/{id}/modules/payroll {"enabled":true}`.
5. Direktor: `PUT payroll/compensation/{member}` → `POST payroll/generate {"month":"2026-11"}` → `POST payroll/{id}/approve`.
6. Ilova → "Men xodimman" → usta hisobi → **Oylik**: "Noyabr 2026 · Tasdiqlangan · 3 000 000 so'm" ✅.

**B) Prod'da (👤 egasining ruxsati bilan)**: sinov muassasasida Oylik modulini yoqish, keyin 5-qadam veb-panel orqali bajariladi:
Direktor → Oylik → Stavkalar → Hisoblash → Tasdiqlash. "To'lash" bosilsa summa Kassaga xarajat bo'lib yoziladi, shuning uchun sinovda faqat
"Tasdiqlash" qilinsin.

## 4. Yo'nalishlar holati (prod)
| Yo'nalish | Holat |
|---|---|
| Go'zallik, Yuz parvarishi, Barber, Stomatologiya, LOR, Wellness & Spa | ✅ ochiq |
| Dorixona, Klinika | ⚠️ `is_active=false`, 2026-11-06 dagi TZ bo'yicha migratsiya 031 da yashirilgan (muassasa soni 0). Funksiyalar kodda bor. 👤 Qaytarish: Super Admin → Muassasa turlari → "Ilovada ko'rinsin" |

## 5. Mobil ilova (1.0.3)
| Nima | Holat |
|---|---|
| Xodim kabineti: Bronlar · Narxlar (faqat direktor/administrator/qabulxona) · Oylik · Xabarlar · Profil | ✅ emulyatorda (`dc89096`) |
| Mijoz rejimidan "Men xodimman" (profil qatori + kirish oynasidagi havola) | ✅ (`fabac82`) |
| OTA (production kanali) | ⚠️ kod GitHub'da, OTA 👤 egasining tasdig'ini kutmoqda |
| Play tekshiruvchisi: mijoz va xodim hisoblari | ✅ `PLAY_TEST_LOGIN.md`; 👤 Play Console → App access ga ikkinchi hisobni qo'shing |

## 6. Infratuzilma
| Nima | Holat |
|---|---|
| Server zaxirasi: cron 03:00, `backups/` 700 root, fayllar 600 | ✅ |
| Mac'dagi nusxa: `sh deploy/pull-backup.sh` → `~/ChronixZaxira` (700/600) | ✅ 2026-12-08 da 36 ta zaxira + media. Haftada bir marta takrorlansin |
| Kalitlar: `~/.chronix/asqar.pem`, `~/.chronix/davrestr.pem` (600); loyiha papkasida `.pem` yo'q | ✅ |
| Server yadrosi va paket yangilanishlari | qarang: SUHBAT_TARIXI (qayta yuklash) |
