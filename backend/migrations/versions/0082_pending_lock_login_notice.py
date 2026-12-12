"""Tasdiqlanmagan muassasa yopiq, Super Admin kirish xabari (sql/083_pending_lock_login_notice.sql)

Revision ID: 0082
Revises: 0081
"""
from pathlib import Path

from alembic import op

revision = "0082"
down_revision = "0081"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "083_pending_lock_login_notice.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
