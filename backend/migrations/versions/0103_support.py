"""Yordam boti: murojaatlar, Super Admin Telegram xabari va javoblar (sql/104_support.sql)

Revision ID: 0103
Revises: 0102
"""
from pathlib import Path

from alembic import op

revision = "0103"
down_revision = "0102"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "104_support.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
