"""Xodimga bron xabari: Telegram nusxasi, darhol uyg'otish, Telegram ulash (sql/078_staff_booking_alerts.sql)

Revision ID: 0077
Revises: 0076
"""
from pathlib import Path

from alembic import op

revision = "0077"
down_revision = "0076"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "078_staff_booking_alerts.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
