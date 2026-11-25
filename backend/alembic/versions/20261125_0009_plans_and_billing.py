"""plans and billing

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-25 19:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "businesses",
        sa.Column("plan", sa.String(length=20), server_default="free", nullable=False),
    )
    op.add_column("businesses", sa.Column("plan_status", sa.String(length=20), nullable=True))
    op.add_column(
        "businesses", sa.Column("plan_renews_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "businesses", sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("businesses", sa.Column("billing_token", sa.String(length=64), nullable=True))
    # Businesses that signed up before plans existed get the same trial as new ones.
    op.execute("UPDATE businesses SET trial_ends_at = now() + interval '14 days'")

    op.create_table(
        "billing_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("pf_payment_id", sa.String(length=64), nullable=False),
        sa.Column("plan", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=True),
        sa.Column("token", sa.String(length=64), nullable=True),
        sa.Column("data", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_billing_events_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_events")),
        sa.UniqueConstraint("pf_payment_id", name=op.f("uq_billing_events_pf_payment_id")),
    )
    op.create_index(
        op.f("ix_billing_events_business_id"), "billing_events", ["business_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_billing_events_business_id"), table_name="billing_events")
    op.drop_table("billing_events")
    for col in ("billing_token", "trial_ends_at", "plan_renews_at", "plan_status", "plan"):
        op.drop_column("businesses", col)
