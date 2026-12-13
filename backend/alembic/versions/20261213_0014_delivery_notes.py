"""delivery notes and proof of delivery; AI writer without tender responses

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-13 10:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _ts(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def _fk(table: str, column: str, target: str, ondelete: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}_{target}"), ondelete=ondelete
    )


def upgrade() -> None:
    op.create_table(
        "delivery_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("deliver_to", sa.Text(), nullable=True),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gps_lat", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("gps_lng", sa.Numeric(precision=9, scale=6), nullable=True),
        sa.Column("signed_by_name", sa.String(length=200), nullable=True),
        sa.Column("captured_by", sa.String(length=20), nullable=True),
        sa.Column("needs_check", sa.Boolean(), nullable=False),
        sa.Column("customer_confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("exception_reason", sa.String(length=500), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        _fk("delivery_notes", "business_id", "businesses", "CASCADE"),
        _fk("delivery_notes", "invoice_id", "invoices", "CASCADE"),
        _fk("delivery_notes", "customer_id", "customers", "RESTRICT"),
        _fk("delivery_notes", "created_by", "users", "SET NULL"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_notes")),
        sa.UniqueConstraint("business_id", "number", name="uq_delivery_notes_number"),
    )
    op.create_index(
        "ix_delivery_notes_business_id_status", "delivery_notes", ["business_id", "status"]
    )
    op.create_index("ix_delivery_notes_invoice_id", "delivery_notes", ["invoice_id"])
    op.create_table(
        "delivery_note_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("delivery_note_id", sa.Uuid(), nullable=False),
        sa.Column("document_line_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=True),
        sa.Column("qty_ordered", sa.Numeric(precision=12, scale=3), nullable=False),
        sa.Column("qty_delivered", sa.Numeric(precision=12, scale=3), nullable=True),
        sa.Column("qty_credited", sa.Numeric(precision=12, scale=3), nullable=False),
        _fk("delivery_note_lines", "delivery_note_id", "delivery_notes", "CASCADE"),
        _fk("delivery_note_lines", "document_line_id", "document_lines", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_note_lines")),
    )
    for col in ("delivery_note_id", "document_line_id"):
        op.create_index(op.f(f"ix_delivery_note_lines_{col}"), "delivery_note_lines", [col])
    op.create_table(
        "delivery_files",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("delivery_note_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("mime", sa.String(length=50), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("wa_message_id", sa.String(length=128), nullable=True),
        _ts("created_at"),
        _fk("delivery_files", "business_id", "businesses", "CASCADE"),
        _fk("delivery_files", "delivery_note_id", "delivery_notes", "CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_delivery_files")),
        sa.UniqueConstraint("wa_message_id", name=op.f("uq_delivery_files_wa_message_id")),
    )
    op.create_index(
        op.f("ix_delivery_files_delivery_note_id"), "delivery_files", ["delivery_note_id"]
    )
    # No tender services: existing documents keep their text under the generic kind.
    op.execute("UPDATE ai_documents SET kind = 'quotation_response' WHERE kind = 'tender_response'")


def downgrade() -> None:
    op.execute("UPDATE ai_documents SET kind = 'tender_response' WHERE kind = 'quotation_response'")
    op.drop_table("delivery_files")
    op.drop_table("delivery_note_lines")
    op.drop_table("delivery_notes")
    op.execute("DELETE FROM document_sequences WHERE kind = 'delivery_note'")
