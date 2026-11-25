"""whatsapp opt-out (STOP)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-25 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "customers",
        sa.Column("whatsapp_opted_out_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Customers who already replied STOP: the audit log is the only record of it.
    op.execute(
        """
        UPDATE customers c SET whatsapp_opted_out_at = a.created_at
        FROM (
            SELECT DISTINCT ON (entity_id) entity_id, created_at, data
            FROM audit_log
            WHERE action = 'customer.whatsapp_opt_in_changed'
            ORDER BY entity_id, created_at DESC
        ) a
        WHERE a.entity_id = c.id::text
          AND (a.data ->> 'opt_in') = 'false'
          AND (a.data ->> 'source') = 'whatsapp_keyword'
          AND c.whatsapp_opt_in = false
        """
    )


def downgrade() -> None:
    op.drop_column("customers", "whatsapp_opted_out_at")
