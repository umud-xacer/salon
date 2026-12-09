"""Muassasa nuqtasi faqat O'zbekiston hududida (sql/076_business_location_uz.sql)

Revision ID: 0075
Revises: 0074
"""
from pathlib import Path

from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "076_business_location_uz.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
