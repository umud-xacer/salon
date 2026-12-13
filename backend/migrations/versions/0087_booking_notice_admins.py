"""Yangi bron xabari mutaxassis va mas'ullarga (sql/088_booking_notice_admins.sql)

Revision ID: 0087
Revises: 0086
"""
from pathlib import Path

from alembic import op

revision = "0087"
down_revision = "0086"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "088_booking_notice_admins.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
