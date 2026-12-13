"""Direktor o'z parolini almashtiradi, Super Admin jurnalda ko'radi (sql/091_owner_password.sql)

Revision ID: 0090
Revises: 0089
"""
from pathlib import Path

from alembic import op

revision = "0090"
down_revision = "0089"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "091_owner_password.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
