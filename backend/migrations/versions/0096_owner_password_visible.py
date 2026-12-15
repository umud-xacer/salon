"""Direktorning o'zi qo'ygan paroli ham Super Admin'ga ko'rinadi (sql/097_owner_password_visible.sql)

Revision ID: 0096
Revises: 0095
"""
from pathlib import Path

from alembic import op

revision = "0096"
down_revision = "0095"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "097_owner_password_visible.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
