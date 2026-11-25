"""credit notes and reminders

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-24
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reminder_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("days_offset", sa.Integer(), nullable=False),
        sa.Column(
            "channel",
            sa.Enum("whatsapp", "email", name="reminderchannel", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column(
            "tone",
            sa.Enum("friendly", "firm", "final", name="remindertone", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("active", sa.Boolean(), nullable=False),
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
            name=op.f("fk_reminder_rules_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminder_rules")),
        sa.UniqueConstraint(
            "business_id", "days_offset", name="uq_reminder_rules_business_id_days"
        ),
    )
    op.create_index(
        op.f("ix_reminder_rules_business_id"), "reminder_rules", ["business_id"], unique=False
    )
    op.create_table(
        "credit_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(length=30), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("vat_total", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("total", sa.Numeric(precision=14, scale=2), nullable=False),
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
            name=op.f("fk_credit_notes_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_credit_notes_customer_id_customers"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_credit_notes_invoice_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_notes")),
        sa.UniqueConstraint("business_id", "number", name="uq_credit_notes_business_id_number"),
    )
    op.create_index(
        op.f("ix_credit_notes_customer_id"), "credit_notes", ["customer_id"], unique=False
    )
    op.create_index(
        op.f("ix_credit_notes_invoice_id"), "credit_notes", ["invoice_id"], unique=False
    )
    op.create_table(
        "reminders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("rule_id", sa.Uuid(), nullable=True),
        sa.Column(
            "channel",
            sa.Enum("whatsapp", "email", name="reminderchannel", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column(
            "tone",
            sa.Enum("friendly", "firm", "final", name="remindertone", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.Enum("due", "sent", "skipped", name="reminderstatus", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("skip_reason", sa.String(length=200), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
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
            name=op.f("fk_reminders_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["customers.id"],
            name=op.f("fk_reminders_customer_id_customers"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["invoice_id"],
            ["invoices.id"],
            name=op.f("fk_reminders_invoice_id_invoices"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["reminder_rules.id"],
            name=op.f("fk_reminders_rule_id_reminder_rules"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reminders")),
        sa.UniqueConstraint("invoice_id", "rule_id", name="uq_reminders_invoice_id_rule_id"),
    )
    op.create_index(
        "ix_reminders_business_id_status", "reminders", ["business_id", "status"], unique=False
    )
    op.create_index(op.f("ix_reminders_customer_id"), "reminders", ["customer_id"], unique=False)
    op.create_index(op.f("ix_reminders_invoice_id"), "reminders", ["invoice_id"], unique=False)
    op.add_column(
        "businesses",
        sa.Column("credit_note_prefix", sa.String(length=10), nullable=False, server_default="CN"),
    )
    op.add_column("document_lines", sa.Column("credit_note_id", sa.Uuid(), nullable=True))
    op.create_index(
        op.f("ix_document_lines_credit_note_id"), "document_lines", ["credit_note_id"], unique=False
    )
    op.create_foreign_key(
        op.f("fk_document_lines_credit_note_id_credit_notes"),
        "document_lines",
        "credit_notes",
        ["credit_note_id"],
        ["id"],
        ondelete="CASCADE",
    )
    # Autogenerate can't see CHECK changes: lines may now belong to a credit note too.
    op.drop_constraint(op.f("ck_document_lines_one_parent"), "document_lines", type_="check")
    op.create_check_constraint(
        op.f("ck_document_lines_one_parent"),
        "document_lines",
        "(CASE WHEN quote_id IS NULL THEN 0 ELSE 1 END)"
        " + (CASE WHEN invoice_id IS NULL THEN 0 ELSE 1 END)"
        " + (CASE WHEN credit_note_id IS NULL THEN 0 ELSE 1 END) = 1",
    )
    op.add_column(
        "invoices",
        sa.Column(
            "amount_credited", sa.Numeric(precision=14, scale=2), nullable=False, server_default="0"
        ),
    )


def downgrade() -> None:
    op.drop_column("invoices", "amount_credited")
    op.drop_constraint(
        op.f("fk_document_lines_credit_note_id_credit_notes"), "document_lines", type_="foreignkey"
    )
    op.drop_index(op.f("ix_document_lines_credit_note_id"), table_name="document_lines")
    op.execute("DELETE FROM document_lines WHERE credit_note_id IS NOT NULL")
    op.drop_constraint(op.f("ck_document_lines_one_parent"), "document_lines", type_="check")
    op.create_check_constraint(
        op.f("ck_document_lines_one_parent"),
        "document_lines",
        "(quote_id IS NULL) <> (invoice_id IS NULL)",
    )
    op.drop_column("document_lines", "credit_note_id")
    op.drop_column("businesses", "credit_note_prefix")
    op.drop_index(op.f("ix_reminders_invoice_id"), table_name="reminders")
    op.drop_index(op.f("ix_reminders_customer_id"), table_name="reminders")
    op.drop_index("ix_reminders_business_id_status", table_name="reminders")
    op.drop_table("reminders")
    op.drop_index(op.f("ix_credit_notes_invoice_id"), table_name="credit_notes")
    op.drop_index(op.f("ix_credit_notes_customer_id"), table_name="credit_notes")
    op.drop_table("credit_notes")
    op.drop_index(op.f("ix_reminder_rules_business_id"), table_name="reminder_rules")
    op.drop_table("reminder_rules")
