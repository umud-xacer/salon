"""Kassa: har mijoz bo'yicha hisob, chegirma/bonus, ko'chadan kelgan mijoz (sql/092_cash_ledger.sql)

Revision ID: 0091
Revises: 0090
"""
from pathlib import Path

from alembic import op

revision = "0091"
down_revision = "0090"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "092_cash_ledger.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
