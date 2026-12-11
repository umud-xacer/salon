"""To'lov qabul qilindi —  to'lov tasdig'i (sql/080_payment_confirmation.sql)

Revision ID: 0079
Revises: 0078
"""
from pathlib import Path

from alembic import op

revision = "0079"
down_revision = "0078"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "080_payment_confirmation.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
