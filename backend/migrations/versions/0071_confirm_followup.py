"""Bronni ikki bosqichli tasdiqlash va 30 daqiqalik kuzatuv (sql/072_confirm_followup.sql)

Revision ID: 0071
Revises: 0070
"""
from pathlib import Path

from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "072_confirm_followup.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
