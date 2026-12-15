"""Sozlamalar — faqat muhit o'zgaruvchilari / .env orqali. Maxfiy qiymatlarning standart qiymati yo'q."""
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"

    # Ilova ikki xil baza roli bilan ulanadi (002_security.sql ga qarang)
    database_url: str                         # app_api — RLS ostida
    auth_database_url: str                    # app_auth — faqat kirish jadvallari
    migration_database_url: str | None = None # jadvallar egasi — faqat migratsiya va CLI

    worker_database_url: str | None = None    # app_worker — fon jarayoni, faqat eslatma funksiyalari

    jwt_secret: SecretStr = Field(min_length=32)
    jwt_issuer: str = "chronix"
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=30, ge=1, le=90)

    # chronix.uz qidiruv tizimlari uchun (app/api/v1/seo.py): sayt manzili va SPA index.html (API konteyneriga ulangan)
    site_url: str = "https://chronix.uz"
    market_index_path: str = "/srv/market/index.html"

    # Ochiq katalog keshi (app/core/cache.py), soniya. 0 — o'chiq
    public_cache_ttl: int = Field(default=30, ge=0, le=600)

    # API himoyasi (app/core/ip_guard.py): oshib ketsa kalit ip_block_minutes ga bloklanadi
    ip_guard_enabled: bool = True
    # Skanerda topilmagan kod nomini ochiq bazalardan izlash (Open Food/Beauty/Products Facts, UPCitemdb). test — o'chiq
    barcode_lookup_external: bool = True
    barcode_lookup_timeout: float = 3.0
    ip_block_minutes: int = Field(default=10, ge=1, le=1440)
    ip_anon_rpm: int = Field(default=1200, ge=10)          # kirmagan: bir IP, daqiqasiga (operator NAT hisobga olingan)
    ip_user_rpm: int = Field(default=600, ge=10)           # kirgan foydalanuvchi + IP, daqiqasiga
    ip_errors_per_min: int = Field(default=300, ge=5)      # 4xx javoblar, daqiqasiga
    ip_auth_failures: int = Field(default=20, ge=3)        # kirish/kod xatolari, 10 daqiqada
    ip_allowlist: list[str] = []                           # hech qachon bloklanmaydi (masalan, ofis IP)

    # Super Admin: parol + Telegram kodi (sql/065). Kod muddati, noto'g'ri urinishlar, blok, qayta yuborish oralig'i
    superadmin_2fa: bool = True
    twofa_ttl_seconds: int = 180
    twofa_max_attempts: int = 3
    twofa_lock_minutes: int = 15
    twofa_resend_seconds: int = 30
    twofa_max_sends: int = 5
    # Kodni qo'shimcha raqamlar Telegramiga ham yuborish imkoni (kirishda tanlanadi). Raqam egasi botga bir marta
    # Telegram orqali kirgan (chat bog'langan) bo'lishi kerak. Masalan: ["+998901234567"]
    superadmin_2fa_phones: list[str] = []

    otp_ttl_seconds: int = 300
    otp_max_attempts: int = 5

    login_max_attempts: int = 5
    login_lock_minutes: int = 15

    cors_origins: list[str] = []

    # Panellarni domen bo'yicha ajratish (app/core/panels.py). Bo'sh — cheklov yo'q
    admin_panel_hosts: list[str] = []          # faqat Super Admin: ["ega.chronix.uz"]
    business_panel_hosts: list[str] = []       # Super Admin kirmaydi: ["www.chronix.uz", "admin.chronix.uz"]
    admin_panel_url: str = "https://ega.chronix.uz"
    business_panel_url: str = "https://www.chronix.uz"

    # Yuklangan rasmlar: papka va ochiq manzil (prod'da Caddy /media ni beradi, https bo'lishi shart)
    media_dir: str = "media"
    geoip_db_path: str = ""          # DB-IP Lite / MaxMind city .mmdb (ixtiyoriy): IP -> hudud (061)
    media_base_url: str = "https://127.0.0.1:8002/media"

    # Ilovadagi Qo'llab-quvvatlash bo'limi. Bo'sh bo'lsa, ilova kontaktni ko'rsatmaydi
    support_phone: str | None = None
    support_telegram: str | None = None
    dev_otp_in_response: bool = True                      # ochiq havolada sinash uchun false qilinadi
    # SMS orqali kirish (telefon + kod) ilova va chronix.uz da ko'rinadimi. false — faqat Telegram/Google
    # (masalan, Eskiz hali test rejimida). Qayta yoqish: .env da SMS_LOGIN_ENABLED=true, ilova yangilanishi shart emas
    sms_login_enabled: bool = True
    sms_provider: Literal["console", "eskiz"] = "console"
    sms_international: bool = False           # Eskiz xorijiy raqamlarga yuboradimi (yoqilmaguncha — faqat +998)
    # Avtomatik xabarlar (tug'ilgan kun, qaytarish) ilovasiz mijozlarga SMS bilan. Yoqishdan oldin Eskiz'da
    # shu matnlar moderatsiyadan o'tishi kerak (sql/069). false — SMS umuman yuborilmaydi, muassasa sozlamasi kutadi
    auto_sms_enabled: bool = False
    # Mobil ilovada (X-Chronix-Client: mobile) ko'rinmaydigan muassasa turlari, vergul bilan; bo'sh — hammasi ko'rinadi
    mobile_hidden_kinds: str = ""          # masalan "clinic"; egasi qarori (2026-11-25): hech narsa yashirilmaydi, Play uchun tashkilot hisobi olinadi
    # O'zi ro'yxatdan o'tgan muassasa: Super Admin tasdiqlagach bepul sinov (sql/070). Worker eslatma va o'chirishni
    # TRIAL_DRY_RUN=false bo'lmaguncha faqat jurnalga yozadi. TRIAL_DAY_SECONDS — sinov uchun "kun" uzunligi.
    trial_days: int = 5
    trial_dry_run: bool = True
    trial_sms_enabled: bool = False           # Eskiz'da matn moderatsiyadan o'tgach
    trial_day_seconds: int = 86400
    eskiz_email: str | None = None
    eskiz_password: SecretStr | None = None
    eskiz_from: str = "4546"
    # Eskiz'da moderatsiyadan o'tgan matnlarga aynan mos bo'lishi kerak
    sms_otp_template: str = "Chronix mobil ilovasiga kirish uchun tasdiqlash kodi: {code}"
    sms_reset_template: str = "Chronix mobil ilovasi parolini tiklash uchun kod: {code}"

    # Telegram orqali kirish (bot foydalanuvchining O'Z raqamini tasdiqlaydi). Token bo'sh — tugma ilovada yashirin.
    # Webhook: POST /api/v1/telegram/webhook, "X-Telegram-Bot-Api-Secret-Token" = telegram_webhook_secret
    telegram_bot_token: SecretStr | None = None
    telegram_bot_username: str | None = None              # "ChronixUzBot" (@ siz)
    telegram_webhook_secret: SecretStr | None = None
    telegram_login_ttl_seconds: int = 600
    # Super Admin uchun ALOHIDA bot (sql/093, app/api/v1/admin_bot.py). Kirish huquqi: asosiy Super Admin raqami va
    # SUPERADMIN_2FA_PHONES. Webhook: POST /api/v1/telegram/webhook/admin; o'rnatish: python -m app.cli admin-bot-webhook
    # Faolsizlik (sql/099): shuncha kun hech kim kirmasa — ogohlantirish; undan keyin grace kun kirmasa — o'chirish.
    # INACTIVITY_PURGE_ENABLED=false — faqat ogohlantirish (o'chirish to'xtaydi)
    inactivity_days: int = Field(default=60, ge=7, le=3650)
    inactivity_grace_days: int = Field(default=7, ge=1, le=90)
    inactivity_purge_enabled: bool = True
    superadmin_bot_token: SecretStr | None = None
    superadmin_bot_webhook_secret: SecretStr | None = None

    # Google orqali kirish: Google Cloud OAuth "Web" mijoz ID si (ID token auditoriyasi). Bo'sh — tugma yashirin.
    google_web_client_id: str | None = None
    google_extra_client_ids: list[str] = []               # qo'shimcha qabul qilinadigan auditoriyalar

    # Google Play tekshiruvchisi uchun doimiy sinov hisobi: shu raqamga SMS yuborilmaydi, kod o'zgarmas.
    # Faqat oddiy mijoz hisobi bo'lishi kerak (biznesga a'zo qilinmasin).
    review_phone: str | None = None
    review_code: SecretStr | None = None

    # Bron eslatmasi: boshlanishidan necha daqiqa oldin yuboriladi va javob uchun necha daqiqa kutiladi
    reminder_lead_minutes: int = Field(default=30, ge=5, le=240)
    # Mijoz javob bermasa, bron vaqtiga shuncha daqiqa qolganda usta va qabulxonaga ogohlantirish
    reminder_alert_before_minutes: int = Field(default=20, ge=1, le=120)
    # Bron tasdiqlangach mijoz shuncha daqiqa ichida "Boraman" demasa — mutaxassisga ilova/panel ogohlantirishi va,
    # Telegram'ini ulagan bo'lsa, bot xabari (sql/072, 073). Bot: TELEGRAM_BOT_TOKEN (kirish boti bilan bir xil)
    confirm_followup_minutes: int = Field(default=30, ge=5, le=240)

    # Yandex HTTP Geocoder (manzil ↔ koordinata). Kalit faqat serverda — mobil ilovaga berilmaydi.
    # Xaritaning o'zi mobil ilovada Yandex MapKit (alohida, mobil kalit) bilan chiziladi.
    yandex_geocoder_api_key: SecretStr | None = None
    # Yandex Maps JavaScript API kaliti — faqat mijoz ilovasidagi xarita uchun (ochiq ilova: bepul shart).
    # Sir emas (brauzerga boradi), Yandex kabinetida HTTP Referer = chronix.uz bilan cheklanadi.
    # Bo'sh bo'lsa ilova OpenStreetMap ishlatadi. Panellar doim OpenStreetMap (yopiq + koordinata saqlanadi).
    yandex_maps_js_key: str | None = None
    # Veb-panel xaritasi uchun ALOHIDA kalit: panel yopiq, Yandex bu kalitni cheklasa ilova xaritasi ishlayveradi
    yandex_maps_panel_key: str | None = None
    yandex_geocoder_lang: str = "ru_RU"

    # Onlayn obuna to'lovi (app/api/v1/billing.py). Kalit bo'sh bo'lsa, o'sha tugma panelda o'chiq turadi.
    # Payme: merchant kabinetidagi Merchant ID va kalit (test rejimida test kaliti). Webhook: POST /api/v1/billing/payme
    payme_merchant_id: str | None = None
    payme_key: SecretStr | None = None
    payme_test_mode: bool = True              # True: test.paycom.uz sahifasi; prod kalitlari olingach False
    # Click: SHOP API. Prepare/Complete manzillari: /api/v1/billing/click/prepare va /complete
    click_service_id: int | None = None
    click_merchant_id: int | None = None
    click_secret_key: SecretStr | None = None
    click_merchant_user_id: int | None = None

    @model_validator(mode="after")
    def _prod_checks(self):
        if self.env == "prod":
            if self.sms_provider == "console":
                raise ValueError("prod muhitida SMS_PROVIDER=console bo'lishi mumkin emas")
            if self.eskiz_email is None or self.eskiz_password is None:
                raise ValueError("prod muhitida ESKIZ_EMAIL va ESKIZ_PASSWORD kerak")
            if "*" in self.cors_origins:
                raise ValueError("prod muhitida CORS '*' taqiqlangan")
            if self.telegram_bot_token is not None and self.telegram_webhook_secret is None:
                raise ValueError("TELEGRAM_BOT_TOKEN bilan TELEGRAM_WEBHOOK_SECRET ham kerak")
            if self.superadmin_bot_token is not None and self.superadmin_bot_webhook_secret is None:
                raise ValueError("SUPERADMIN_BOT_TOKEN bilan SUPERADMIN_BOT_WEBHOOK_SECRET ham kerak")
        if self.review_code is not None and not (self.review_code.get_secret_value().isdigit()
                                                  and len(self.review_code.get_secret_value()) == 6):
            raise ValueError("REVIEW_CODE 6 xonali raqam bo'lishi kerak")
        return self

    @property
    def telegram_login_enabled(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_bot_username and self.telegram_webhook_secret)

    @property
    def google_audiences(self) -> list[str]:
        return [a for a in [self.google_web_client_id, *self.google_extra_client_ids] if a]

    @property
    def expose_dev_otp(self) -> bool:
        """Dev/test da OTP kodi javobda qaytariladi (SMS yuborilmaydi)."""
        return self.env != "prod" and self.sms_provider == "console" and self.dev_otp_in_response


@lru_cache
def get_settings() -> Settings:
    return Settings()
