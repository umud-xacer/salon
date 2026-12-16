"""Muassasa o'chirilganda qoldiq qolmasin: jurnallar, hisoblar, parol nusxalari (sql/101_business_delete_cleanup.sql)

Revision ID: 0100
Revises: 0099
"""
from pathlib import Path

from alembic import op

revision = "0100"
down_revision = "0099"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "101_business_delete_cleanup.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
