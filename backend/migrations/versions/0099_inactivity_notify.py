"""Faolsizlik xabarlari: Super Admin, direktor va odamning o'zi (sql/100_inactivity_notify.sql)

Revision ID: 0099
Revises: 0098
"""
from pathlib import Path

from alembic import op

revision = "0099"
down_revision = "0098"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "100_inactivity_notify.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
