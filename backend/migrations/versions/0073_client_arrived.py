"""Mijoz "Keldim" -> xodim va administratorga bildirishnoma (sql/074_client_arrived.sql)

Revision ID: 0073
Revises: 0072
"""
from pathlib import Path

from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "074_client_arrived.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
