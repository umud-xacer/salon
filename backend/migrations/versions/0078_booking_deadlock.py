"""Bir vaqtdagi bronlar: deadlock -> "Bu vaqt band" (sql/079_booking_deadlock.sql)

Revision ID: 0078
Revises: 0077
"""
from pathlib import Path

from alembic import op

revision = "0078"
down_revision = "0077"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "079_booking_deadlock.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
