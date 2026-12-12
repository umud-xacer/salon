"""Bo'sh vaqtga tezkor bron: kassir va xodimlar (sql/085_quick_booking.sql)

Revision ID: 0084
Revises: 0083
"""
from pathlib import Path

from alembic import op

revision = "0084"
down_revision = "0083"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "085_quick_booking.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
