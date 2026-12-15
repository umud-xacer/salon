"""Mijoz 10 daqiqa qolguncha bekor qiladi (sql/095_client_cancel_10min.sql)

Revision ID: 0094
Revises: 0093
"""
from pathlib import Path

from alembic import op

revision = "0094"
down_revision = "0093"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "095_client_cancel_10min.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
