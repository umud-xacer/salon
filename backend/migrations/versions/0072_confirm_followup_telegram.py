"""30 daqiqalik eslatma: SMS o'rniga Telegram (sql/073_confirm_followup_telegram.sql)

Revision ID: 0072
Revises: 0071
"""
from pathlib import Path

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "073_confirm_followup_telegram.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
