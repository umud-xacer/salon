"""Ish vaqti yagona qoida: jadval ∩ muassasa ish vaqti (sql/096_effective_hours.sql)

Revision ID: 0095
Revises: 0094
"""
from pathlib import Path

from alembic import op

revision = "0095"
down_revision = "0094"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "096_effective_hours.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
