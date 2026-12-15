"""Obuna tugashi Super Admin botiga bildiriladi (sql/098_subscription_alerts.sql)

Revision ID: 0097
Revises: 0096
"""
from pathlib import Path

from alembic import op

revision = "0097"
down_revision = "0096"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "098_subscription_alerts.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
