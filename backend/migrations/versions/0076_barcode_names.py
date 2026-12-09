"""Shtrix-kod -> nom: o'rganish va tashqi manba keshi (sql/077_barcode_names.sql)

Revision ID: 0076
Revises: 0075
"""
from pathlib import Path

from alembic import op

revision = "0076"
down_revision = "0075"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "077_barcode_names.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
