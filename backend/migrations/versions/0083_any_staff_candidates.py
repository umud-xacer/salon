"""Istalgan usta: noto'g'ri "topilmadi" xatosi (sql/084_any_staff_candidates.sql)

Revision ID: 0083
Revises: 0082
"""
from pathlib import Path

from alembic import op

revision = "0083"
down_revision = "0082"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "084_any_staff_candidates.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
