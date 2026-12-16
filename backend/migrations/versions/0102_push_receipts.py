"""Expo push receipts: o'lik tokenlarni to'liq tozalash (sql/103_push_receipts.sql)

Revision ID: 0102
Revises: 0101
"""
from pathlib import Path

from alembic import op

revision = "0102"
down_revision = "0101"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "103_push_receipts.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
