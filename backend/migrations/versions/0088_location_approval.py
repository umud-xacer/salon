"""Lokatsiya: direktor qo'yadi, Super Admin tasdiqlaydi (sql/089_location_approval.sql)

Revision ID: 0088
Revises: 0087
"""
from pathlib import Path

from alembic import op

revision = "0088"
down_revision = "0087"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "089_location_approval.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
