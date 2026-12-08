# Chronix mobil — Mac'da ishlash, Google Play va App Store'ga chiqarish (2026-12-07, yangilangan 2026-12-08)

Bu yo'riqnoma 2026-12-07 dagi o'zgarishlardan keyin yozildi: rol tanlash ekrani ("Men mijozman" / "Men xodimman"),
mijozning parol bilan kirishi va xodim kabineti. Belgilar: 👤 — buni faqat egasi qiladi, 🤖 — buni Claude qila oladi.

---

## 1. Mac'da ko'rib turish: VS Code + emulyator

Mac: Intel, 2019, macOS 15. Shu sabab **iOS ilovasini Mac'ning o'zida build qilib bo'lmaydi**
(Expo SDK 58 uchun Xcode 26.4+ kerak, bu Mac'ga esa faqat 26.3 o'rnatiladi). Kundalik ishlar Android emulyatorida
qilinadi, iOS esa EAS bulutida build qilinib, TestFlight orqali iPhone'da sinaladi.

### 1.1 Bir martalik sozlash
```bash
# Loyihani VS Code'da ochish
open -a "Visual Studio Code" "$HOME/Desktop/02 - Loyxalar/loyxalar/salon"

# Emulyator orqa fonda sekinlashmasin (macOS App Nap'ni o'chirish)
defaults write com.google.android.emulator NSAppSleepDisabled -bool YES

# node_modules ichidagi dasturlarga ishga tushish huquqi (macOS ba'zan olib qo'yadi — "EACCES" xatosi)
cd "$HOME/Desktop/02 - Loyxalar/loyxalar/salon/mobile"
chmod +x node_modules/.bin/* node_modules/*/bin/* 2>/dev/null
xattr -dr com.apple.quarantine node_modules 2>/dev/null
```

### 1.2 Har kuni (3 ta terminal; VS Code'da: Terminal → New Terminal)
**1-terminal — emulyator** (tezkor rejim):
```bash
~/Library/Android/sdk/emulator/emulator -avd Pixel_7 -gpu host -no-boot-anim -no-audio -no-snapshot-save -cores 4 -memory 3072
```
**2-terminal — Metro** (kod o'zgarsa, ilova o'zi yangilanadi):
```bash
cd "$HOME/Desktop/02 - Loyxalar/loyxalar/salon/mobile"
EXPO_PUBLIC_API_URL=https://api.chronix.uz npx expo start --dev-client --port 8082
```
`EXPO_PUBLIC_API_URL` ni berish shart: busiz ilova lokal serverni (10.0.2.2:8001) qidiradi va
"Server bilan aloqa yo'q" xatosini chiqaradi.

**3-terminal — ilovani Metro'ga ulash:**
```bash
adb reverse tcp:8082 tcp:8082
adb shell am start -a android.intent.action.VIEW -d "exp+chronix://expo-development-client/?url=http%3A%2F%2F127.0.0.1%3A8082"
```
Emulyatorda dev-build o'rnatilmagan bo'lsa, `mobile/` ichida `npx expo run:android` buyrug'ini bir marta ishga tushiring
(10–20 daqiqa ketadi; ishlash uchun JDK 21 kerak).

### 1.3 Foydali
- Ekranni qo'lda yangilash: emulyatorda `R` tugmasini ikki marta bosing, menyu uchun `Cmd+M` bosing.
- TypeScript tekshiruvi: `node node_modules/typescript/bin/tsc --noEmit`.
- Emulyator joylashuvi standart holatda Kaliforniyada turadi, shuning uchun xarita "0 ta muassasa" ko'rsatadi.
  Emulyator oynasida `…` → Location bo'limiga Toshkent koordinatalarini (41.3111, 69.2797) kiriting va "Set location" ni bosing.
- Xotira yetmay qolsa (Gradle build "exit 137"), build qilish vaqtida emulyatorni yopib turing.

---

## 2. Google Play: yangi versiya chiqarish

O'zgarishlar faqat JS kodda, shuning uchun ikki yo'l bor:
- **A) OTA** (tez, do'kon tekshiruvisiz): `npx eas-cli update --channel production --message "Rol tanlash, xodim kabineti"`.
  Bu faqat telefonda shu runtimeVersion'li ilova o'rnatilgan bo'lsa ishlaydi. 👤 ruxsatingiz bilan.
- **B) Yangi .aab** (do'kondagi ilova, skrinshotlar va tavsif yangilanadi) — quyidagi qadamlar.

### 2.1 Build 🤖/👤
```bash
cd "$HOME/Desktop/02 - Loyxalar/loyxalar/salon/mobile"
npx eas-cli build --platform android --profile production     # versionCode avtomatik oshadi (remote)
```
Versiya `app.json` da 1.0.3 (oxirgi Play relizi: 1.0.2, versionCode 5).

### 2.2 Play Console 👤
1. **Тестирование → Закрытое тестирование → Alpha → Создать выпуск** → .aab ni yuklang.
   Примечания (ru-RU): `Выбор роли: клиент или сотрудник. Вход по паролю. Кабинет сотрудника: записи на день, уведомления.`
2. **Контент приложения → Учетные данные** — tekshiruvchi uchun yo'riqnomani yangilang (yangi oqim bor):
   > Open the app → tap **"Men mijozman"** (I'm a customer) → Profile tab → **"Kirish yoki ro'yxatdan o'tish"** →
   > **"Parol bilan kirish"** → enter the phone number and password below.
   Raqam va parol: `loyxalar/PLAY_TEST_LOGIN.md` (repoga qo'yilmaydi).
   Xodim kabineti uchun ikkinchi hisob ham qo'shing (tavsiya: qabulxona — unda "Narxlar" tabi ham ko'rinadi):
   > Staff account: on the first screen tap **"Men xodimman"** (I'm staff) → enter the phone number and password.
   > If the app is already in customer mode: **Profile → "Men xodimman"** (or the link at the bottom of the sign-in sheet).
   Примечания (ru-RU) yangi relizga: `Кабинет сотрудника: вкладки «Цены» (сетка цен мастеров) и «Зарплата».`
3. **Ma'lumotlar xavfsizligi** — yangi ma'lumot turi qo'shilmadi, o'zgartirish kerak emas.
4. Reliz → **Проверить** → **Начать развертывание**. Tekshiruv odatda 1–3 kun davom etadi.
5. Yopiq testda **12+ sinovchi 14 kun** davomida ilovadan foydalangandan keyin **Production** relizi so'raladi.
   Eslatma: tibbiyot yo'nalishi (stomatologiya, LOR) sabab Play **tashkilot hisobini** talab qilgan. Bu masala hal
   bo'lmaguncha production rad etilishi mumkin. Yo'nalishlar yashirilmaydi (egasining qarori).

---

## 3. iOS: TestFlight va App Store

To'liq ro'yxat: `docs/app-store/APP_STORE_QADAMLAR.md`. Qisqacha:

### 3.1 Faqat egasi qiladi 👤
1. **Apple Developer Program** (99 $/yil). 2026-12-02 da "entity type" bosqichida to'xtagan.
   Shaxsiy yoki tashkilot hisobi kerakligini tanlang (tashkilot uchun D-U-N-S raqami kerak).
2. `npx eas-cli@latest login` — **umud-xacer** hisobi bilan kiring.
3. App Store Connect → Agreements (shartnoma) → **New App**: Bundle ID `uz.chronix.app`, SKU `chronix-ios`.

### 3.2 Build va TestFlight 🤖/👤
```bash
cd "$HOME/Desktop/02 - Loyxalar/loyxalar/salon/mobile"
npx eas-cli@latest build --platform ios --profile production   # sertifikat va provisioning'ni EAS o'zi yaratadi
npx eas-cli@latest submit --platform ios --latest               # App Store Connect → TestFlight
```
Birinchi buildda Apple ID va 2FA kodi so'raladi (👤). Sertifikatlarni qo'lda yaratish kerak emas:
"Let EAS manage credentials" variantini tanlang.
TestFlight → Internal Testing bo'limiga o'zingizni qo'shing va iPhone'ga **TestFlight** ilovasi orqali o'rnating.

### 3.3 App Store'ga yuborishdan oldin
| Talab | Holat |
|---|---|
| Mehmon rejimi (kirmasdan ko'rish) — 5.1.1 | ✅ "Men mijozman" → ilova ochiladi |
| Hisobni o'chirish — 5.1.1(v) | ✅ ilova ichida bor |
| Review uchun hisob | 👤 App Review Information: mijoz hisobi va **xodim** hisobi. Yo'riqnomani 2.2-banddan oling |
| 4.8 Login Services (Telegram/Google) | ⚠️ Sign in with Apple qo'shish tavsiya etiladi — qaror kerak |
| 1.2 Sharhlar uchun "Shikoyat qilish" | ⚠️ hali yo'q |
| Skrinshotlar 1320×2868 yoki 1290×2796 | 👤 TestFlight'dan keyin iPhone'da olinadi |

---

## 4. Yangi oqimni sinash ro'yxati (har bir build'dan keyin)
1. Birinchi ochilish → rol tanlash ekrani chiqadi, UZ/RU almashtirgich ishlaydi.
2. "Men xodimman" → noto'g'ri parol kiritilsa → "Login yoki parol noto'g'ri".
3. "Men xodimman" → mijoz hisobi bilan kirilsa → kirish rad etiladi ("xodim emas").
4. "Men xodimman" → to'g'ri xodim login-paroli → "Bronlar" kabineti ochiladi (kun tasmasi, statistika, kartochkalar).
5. Ilovani yopib qayta ochish → kirish so'ralmaydi (sessiya saqlangan).
6. Xodim → Profil → Chiqish → rol tanlash ekrani chiqadi.
6a. Mijoz rejimida (kirmagan): Profil → "Men xodimman" va kirish oynasi pastidagi havola → rol tanlash ekrani.
6b. Qabulxona/administrator/direktor: pastki menyuda "Narxlar" bor (xizmat × usta narxi, ustaga xos narx ko'k).
    Usta (staff): "Narxlar" ko'rinmaydi; "Oylik" — tasdiqlangan oyliklar (modul o'chiq bo'lsa "yoqilmagan").
7. "Men mijozman" → ilova kirmasdan ishlaydi, barcha yo'nalishlar ko'rinadi.
8. Profil → Kirish → "Parol bilan kirish" → sinov hisobi bilan kirish ishlaydi.
9. "Parolni unutdingizmi?" bosilsa → kod SMS yoki Telegram orqali keladi.
10. Xarita: belgilarda logotip yoki rasm, ★ reyting yoki "Yangi", chegirma; tanlangan belgi kattalashadi.
