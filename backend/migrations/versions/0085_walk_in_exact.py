"""Hozirgi bron: bufer va xona hisobga olinadi (sql/086_walk_in_exact.sql)

Revision ID: 0085
Revises: 0084
"""
from pathlib import Path

from alembic import op

revision = "0085"
down_revision = "0084"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "086_walk_in_exact.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
