"""Super Admin kirish xabari: qayta urinish va urinishlar (sql/087_login_alert_retry.sql)

Revision ID: 0086
Revises: 0085
"""
from pathlib import Path

from alembic import op

revision = "0086"
down_revision = "0085"
branch_labels = None
depends_on = None

SQL_DIR = Path(__file__).resolve().parents[2] / "sql"


def upgrade() -> None:
    sql = (SQL_DIR / "087_login_alert_retry.sql").read_text(encoding="utf-8")
    op.get_bind().connection.driver_connection.execute(sql)


def downgrade() -> None:
    raise NotImplementedError
