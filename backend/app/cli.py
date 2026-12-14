"""Boshqaruv buyruqlari (jadvallar egasi — MIGRATION_DATABASE_URL bilan ishlaydi).

    python -m app.cli setup-roles
        app_api / app_auth / app_worker rollariga LOGIN va parol beradi
        (parollar DATABASE_URL, AUTH_DATABASE_URL va WORKER_DATABASE_URL dan).
    python -m app.cli sms-check [--phone +998901234567] [--text "..."]
        Eskiz hisobini tekshiradi.
    python -m app.cli create-superadmin --phone +998901234567 --name "Ism Familiya"
        Super Admin yaratadi. Parol so'raladi (ekranda ko'rinmaydi).

Super Admin bayrog'ini API orqali o'rnatib bo'lmaydi (bazadagi guard_users triggeri) — faqat shu buyruq orqali.
"""
import argparse
import getpass
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.core.security import hash_password, normalize_phone, validate_password_strength


def _owner_engine():
    url = get_settings().migration_database_url
    if not url:
        sys.exit("MIGRATION_DATABASE_URL o'rnatilmagan")
    return create_engine(url)


def setup_roles() -> None:
    s = get_settings()
    with _owner_engine().begin() as conn:
        for dsn in filter(None, (s.database_url, s.auth_database_url, s.worker_database_url)):
            url = make_url(dsn)
            if url.username not in ("app_api", "app_auth", "app_worker") or not url.password:
                sys.exit(f"URL foydalanuvchisi app_api/app_auth/app_worker va parolli bo'lishi kerak: {url.username}")
            # Parol identifikator emas, satr literal sifatida qo'yiladi
            pw = conn.exec_driver_sql("SELECT quote_literal(%s)", (url.password,)).scalar()
            conn.exec_driver_sql(f'ALTER ROLE "{url.username}" LOGIN PASSWORD {pw}')
            conn.exec_driver_sql(f'GRANT CONNECT ON DATABASE "{url.database}" TO "{url.username}"')
    print("Rollar sozlandi")


def create_superadmin(phone: str, name: str, password: str | None) -> None:
    phone = normalize_phone(phone)
    password = password or getpass.getpass("Parol: ")
    validate_password_strength(password)
    with _owner_engine().begin() as conn:
        uid = conn.execute(text("""
            INSERT INTO users (phone, full_name, password_hash, is_superadmin)
            VALUES (:phone, :name, :ph, true)
            ON CONFLICT (phone) DO UPDATE
               SET is_superadmin = true, password_hash = EXCLUDED.password_hash,
                   token_version = users.token_version + 1
            RETURNING id
        """), {"phone": phone, "name": name, "ph": hash_password(password)}).scalar()
    print(f"Super Admin tayyor: id={uid} {phone}")


def sms_check(phone: str | None, text: str) -> None:
    """Eskiz hisobini tekshiradi: login, keyin (--phone berilsa) bitta haqiqiy SMS. SMS pullik."""
    from app.services import sms
    try:
        sms._login()
        print("Eskiz login: OK")
        if phone:
            sms._send_eskiz(normalize_phone(phone), text)
            print("SMS yuborildi")
    except sms.SmsError as e:
        sys.exit(f"Xato: {e}")


def admin_bot_webhook(url: str) -> None:
    """Super Admin boti: webhook, buyruqlar va tavsif. Token va sir — .env (SUPERADMIN_BOT_TOKEN, ..._WEBHOOK_SECRET)."""
    from app.services import telegram_bot as tg
    s = get_settings()
    if s.superadmin_bot_token is None or s.superadmin_bot_webhook_secret is None:
        sys.exit("SUPERADMIN_BOT_TOKEN va SUPERADMIN_BOT_WEBHOOK_SECRET kerak")
    try:
        tg._call("setWebhook", {"url": url, "secret_token": s.superadmin_bot_webhook_secret.get_secret_value(),
                                "allowed_updates": ["message", "callback_query"], "drop_pending_updates": True}, admin=True)
        tg._call("setMyCommands", {"commands": [{"command": "start", "description": "Bosh menyu"},
                                                {"command": "chiqish", "description": "Bu Telegramni botdan uzish"}]}, admin=True)
        tg._call("setMyDescription", {"description": "Chronix boshqaruv boti. Faqat Super Adminlar uchun."}, admin=True)
        info = tg._call("getWebhookInfo", {}, admin=True)
    except tg.TelegramError as e:
        sys.exit(f"Xato: {e}")
    print(f"Webhook: {info.get('url')} kutayotgan={info.get('pending_update_count')} xato={info.get('last_error_message')}")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup-roles")
    sa = sub.add_parser("create-superadmin")
    sa.add_argument("--phone", required=True)
    sa.add_argument("--name", required=True)
    sa.add_argument("--password", help="faqat avtomatlashtirish uchun; odatda so'raladi")
    sc = sub.add_parser("sms-check")
    sc.add_argument("--phone", help="berilsa, shu raqamga bitta haqiqiy SMS ketadi")
    sc.add_argument("--text", default="Bu Eskiz dan test", help="Eskiz'da tasdiqlangan matn")
    sub.add_parser("make-thumbs", help="eski rasmlar uchun xarita kichik nusxalari (_t.webp)")
    ab = sub.add_parser("admin-bot-webhook", help="Super Admin botini serverga ulash")
    ab.add_argument("--url", required=True, help="https://.../api/v1/telegram/webhook/admin")
    args = p.parse_args(argv)

    if args.cmd == "setup-roles":
        setup_roles()
    elif args.cmd == "create-superadmin":
        create_superadmin(args.phone, args.name, args.password)
    elif args.cmd == "sms-check":
        sms_check(args.phone, args.text)
    elif args.cmd == "admin-bot-webhook":
        admin_bot_webhook(args.url)
    elif args.cmd == "make-thumbs":
        from app.services.media import backfill_thumbs
        made, failed = backfill_thumbs()
        print(f"Yaratildi: {made}, xato: {failed}")


if __name__ == "__main__":
    main()
