"""Yordam boti: qaysi akkaunt haqida (about_phone) va bog'lanish telefoni (sql/105_support_accounts.sql)

Revision ID: 0104
Revises: 0103
"""
from pathlib import Path

from alembic import op

revision = "0104"
down_revision = "0103"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "105_support_accounts.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
