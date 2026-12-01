# Chronix — App Store'ga chiqarish (2026-12-01)

## 1. Nega build EAS bulutida
- Bu Mac: MacBookPro15,4 (Intel, 2019), macOS 15.8.3. Apple jadvalida macOS 26 uchun bu model yo'q.
- macOS 15.6+ da ishlaydigan oxirgi Xcode — 26.3. Expo SDK 58 esa **Xcode 26.4+** talab qiladi.
- EAS'ning `sdk-58` obrazi: macOS Tahoe 26.6, **Xcode 27.1**. Shuning uchun lokal Xcode kerak emas.
- 2027-yil aprelidan Apple iOS 27 SDK talab qiladi; EAS obrazi bunga mos.

## 2. Kodda qilingani
- `app.json`: `expo-secure-store` dagi `faceIDPermission: false` Info.plist'dan `NSFaceIDUsageDescription` ni o'chirardi — tuzatildi.
- `src/socialAuth.ts`: iOS'da Google tugmasi yashirildi (iosClientId yo'q; Apple 4.8).
- Tekshirildi (nusxada): `tsc` 0, `expo prebuild -p ios` 0, `expo export -p ios` 0. Qurilmada yoki native build'da sinalmagan.

## 3. Faqat egasi qiladigan ishlar
1. Apple Developer Program (developer.apple.com/programs) — yiliga 99 $, Apple ID'da 2FA. Tashkilot uchun D-U-N-S.
2. `npx eas-cli@latest login` — **umud-xacer** hisobi bilan (2026-12-01 da bu Mac'da `nurullo_myweb` turibdi).
3. App Store Connect → Business: shartnoma; DSA savdogar (trader) maqomi.
4. App Store Connect → Apps → + → New App: iOS, nom, til Russian, Bundle ID `uz.chronix.app`, SKU `chronix-ios`.

## 4. Buyruqlar (`salon/mobile` ichida)
```bash
npm ci
npx eas-cli@latest build --platform ios --profile production    # birinchi marta Apple ID so'raydi
npx eas-cli@latest submit --platform ios --latest                # TestFlight'ga
```

## 5. Do'kon matnlari (ru)
- **Название (≤30):** Chronix — онлайн-запись
- **Подзаголовок (≤30):** Запись в салоны и барбершопы
- **Ключевые слова (≤100):** запись,салон красоты,барбершоп,спа,маникюр,стрижка,мастер,бронь,косметолог,ташкент,beauty,barber
- **Описание:** `docs/play-store/STORE_LISTING.md` dagi ru matn, bitta qator almashadi:
  «Вход в один клик через Telegram или Google, Face ID / отпечаток» → «Вход через Telegram или по паролю, Face ID»
- **Категория:** Lifestyle. **Цена:** бесплатно.
- **Support URL:** https://chronix.uz · **Privacy Policy:** https://chronix.uz/privacy

## 6. Anketalar
- **App Privacy:** `docs/play-store/PLAY_CONSOLE_JAVOBLAR.md` 5-band jadvali asos (iOS'da Google email qatori yo'q). Tracking: No.
- **Export compliance:** `usesNonExemptEncryption: false` yozilgan.
- **Age rating:** sharhlar bor (user-generated content) — "ha".
- **Review login:** `loyxalar/PLAY_TEST_LOGIN.md` (repoga qo'yilmaydi); sinov hisobi serverda faolligini tekshirish.
- **Skrinshotlar:** Android'niki (1080×1920) Apple o'lchamiga to'g'ri kelmaydi. Kerak: masalan 1206×2622 yoki 1179×2556,
  katta ekran uchun 1320×2868 / 1290×2796. TestFlight'dan keyin iPhone'da olinadi.

## 7. Rad etilish xavflari
| Qoida | Holat |
|---|---|
| 4.8 Login Services | Google iOS'da yashirildi. **Telegram** kirishi ham "uchinchi tomon" deb ko'rilishi mumkin — eng ishonchlisi Sign in with Apple qo'shish (mobil + backend). Qaror kerak. |
| 1.2 Foydalanuvchi kontenti | `Reviews.tsx` / `review.tsx` da shikoyat/bloklash topilmadi (matn qidiruvi). Yuborishdan oldin qo'shish kerak. |
| 5.1.1(v) Hisobni o'chirish | Ilova ichida bor. |
| Tibbiyot | Stomatologiya/LOR bor; Play buni tashkilot hisobisiz rad etgan. Apple ham tashkilot hisobini so'rashi mumkin. |

## 8. Ochiq savollar
- Sign in with Apple qo'shiladimi?
- Apple hisobi shaxsiymi yoki tashkilot (YaTT/MChJ)?
- Sharhga "Shikoyat qilish" tugmasi.
