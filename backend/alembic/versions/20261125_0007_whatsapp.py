"""whatsapp messages and automation settings

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, length=20)


def upgrade() -> None:
    op.add_column(
        "businesses",
        sa.Column("wa_auto_reminders", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column(
        "businesses",
        sa.Column("wa_monthly_report", sa.Boolean(), server_default=sa.true(), nullable=False),
    )

    op.create_table(
        "whatsapp_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("direction", _enum("wadirection", "inbound", "outbound"), nullable=False),
        sa.Column("kind", _enum("wakind", "text", "document", "template", "media"), nullable=False),
        sa.Column(
            "status",
            _enum("wastatus", "queued", "sent", "delivered", "read", "failed", "received"),
            nullable=False,
        ),
        sa.Column("phone", sa.String(length=20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("template_name", sa.String(length=60), nullable=True),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("doc_type", sa.String(length=20), nullable=True),
        sa.Column("doc_id", sa.Uuid(), nullable=True),
        sa.Column("doc_label", sa.String(length=60), nullable=True),
        sa.Column("media_id", sa.String(length=128), nullable=True),
        sa.Column("media_type", sa.String(length=20), nullable=True),
        sa.Column("media_mime", sa.String(length=100), nullable=True),
        sa.Column("media_filename", sa.String(length=200), nullable=True),
        sa.Column("wa_message_id", sa.String(length=128), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["businesses.id"],
            name=op.f("fk_whatsapp_messages_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_whatsapp_messages_customer_id_customers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_whatsapp_messages_created_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_whatsapp_messages")),
        sa.UniqueConstraint("wa_message_id", name=op.f("uq_whatsapp_messages_wa_message_id")),
    )
    op.create_index(
        "ix_whatsapp_messages_business_customer",
        "whatsapp_messages",
        ["business_id", "customer_id", "created_at"],
    )
    op.create_index(
        "ix_whatsapp_messages_document", "whatsapp_messages", ["business_id", "doc_type", "doc_id"]
    )
    # Inbound routing looks up the latest message to a phone number.
    op.create_index("ix_whatsapp_messages_phone", "whatsapp_messages", ["phone", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_whatsapp_messages_phone", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_document", table_name="whatsapp_messages")
    op.drop_index("ix_whatsapp_messages_business_customer", table_name="whatsapp_messages")
    op.drop_table("whatsapp_messages")
    op.drop_column("businesses", "wa_monthly_report")
    op.drop_column("businesses", "wa_auto_reminders")
