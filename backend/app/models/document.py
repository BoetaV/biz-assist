"""Quotes, invoices, their lines, payments, and the per-business number sequences."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.customer import Customer


def _enum(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=20, validate_strings=True)


class DocumentKind(StrEnum):
    quote = "quote"
    invoice = "invoice"
    credit_note = "credit_note"
    delivery_note = "delivery_note"


class QuoteStatus(StrEnum):
    draft = "draft"
    sent = "sent"
    accepted = "accepted"
    declined = "declined"
    converted = "converted"
    # "expired" is derived (sent + valid_until in the past), never stored.


class InvoiceStatus(StrEnum):
    draft = "draft"
    sent = "sent"
    partially_paid = "partially_paid"
    paid = "paid"
    credited = "credited"  # fully cancelled by credit notes, nothing paid
    void = "void"
    # "overdue" is derived (sent/partially_paid + due_date in the past), never stored.


class PaymentMethod(StrEnum):
    eft = "eft"
    cash = "cash"
    card = "card"
    payment_link = "payment_link"
    other = "other"


class DocumentSequence(Base):
    """Next number per business and kind. Row-locked when a document is issued (gap-free)."""

    __tablename__ = "document_sequences"

    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[DocumentKind] = mapped_column(_enum(DocumentKind), primary_key=True)
    next_value: Mapped[int] = mapped_column(default=1)


class _DocumentFields(TimestampMixin):
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Null while a draft: numbers are assigned on issue so deleted drafts never leave gaps.
    number: Mapped[str | None] = mapped_column(String(30))
    issue_date: Mapped[date]
    subtotal: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    vat_total: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    total: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    notes: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None]


class Quote(_DocumentFields, Base):
    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("business_id", "number", name="uq_quotes_business_id_number"),
        Index("ix_quotes_business_id_status", "business_id", "status"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    # RESTRICT: customers with documents can't be deleted (SARS keeps records for 5 years).
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[QuoteStatus] = mapped_column(_enum(QuoteStatus), default=QuoteStatus.draft)
    valid_until: Mapped[date]
    accepted_at: Mapped[datetime | None]
    declined_at: Mapped[datetime | None]
    converted_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="SET NULL", use_alter=True)
    )

    customer: Mapped[Customer] = relationship(lazy="raise")
    lines: Mapped[list[DocumentLine]] = relationship(
        primaryjoin="Quote.id == DocumentLine.quote_id",
        order_by="DocumentLine.position",
        cascade="all, delete-orphan",
        lazy="raise",
    )


class Invoice(_DocumentFields, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("business_id", "number", name="uq_invoices_business_id_number"),
        Index("ix_invoices_business_id_status", "business_id", "status"),
        Index("ix_invoices_business_id_due_date", "business_id", "due_date"),
    )

    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    status: Mapped[InvoiceStatus] = mapped_column(_enum(InvoiceStatus), default=InvoiceStatus.draft)
    due_date: Mapped[date]
    amount_paid: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    amount_credited: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    # balance = total - amount_paid - amount_credited
    balance: Mapped[Decimal] = mapped_column(default=Decimal("0.00"))
    source_quote_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="SET NULL")
    )
    voided_at: Mapped[datetime | None]
    void_reason: Mapped[str | None] = mapped_column(String(500))

    customer: Mapped[Customer] = relationship(lazy="raise")
    lines: Mapped[list[DocumentLine]] = relationship(
        primaryjoin="Invoice.id == DocumentLine.invoice_id",
        order_by="DocumentLine.position",
        cascade="all, delete-orphan",
        lazy="raise",
    )
    payments: Mapped[list[Payment]] = relationship(
        order_by="Payment.paid_at", cascade="all, delete-orphan", lazy="raise"
    )
    credit_notes: Mapped[list[CreditNote]] = relationship(
        order_by="CreditNote.issue_date", back_populates="invoice", lazy="raise"
    )


class CreditNote(TimestampMixin, Base):
    """Reduces what's owed on an issued invoice (SARS: corrections go through credit notes).

    Issued immediately with its own gap-free number; never edited or deleted.
    """

    __tablename__ = "credit_notes"
    __table_args__ = (
        UniqueConstraint("business_id", "number", name="uq_credit_notes_business_id_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT"), index=True
    )
    number: Mapped[str] = mapped_column(String(30))
    issue_date: Mapped[date]
    reason: Mapped[str] = mapped_column(String(500))
    subtotal: Mapped[Decimal]
    vat_total: Mapped[Decimal]
    total: Mapped[Decimal]

    customer: Mapped[Customer] = relationship(lazy="raise")
    invoice: Mapped[Invoice] = relationship(back_populates="credit_notes", lazy="raise")
    lines: Mapped[list[DocumentLine]] = relationship(
        primaryjoin="CreditNote.id == DocumentLine.credit_note_id",
        order_by="DocumentLine.position",
        cascade="all, delete-orphan",
        lazy="raise",
    )


class DocumentLine(Base):
    """A line on a quote, invoice or credit note (exactly one parent FK is set).

    Two nullable FKs instead of a polymorphic (document_type, document_id) pair, so the
    database enforces integrity and cascades deletes.
    """

    __tablename__ = "document_lines"
    __table_args__ = (
        CheckConstraint(
            "(CASE WHEN quote_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN invoice_id IS NULL THEN 0 ELSE 1 END)"
            " + (CASE WHEN credit_note_id IS NULL THEN 0 ELSE 1 END) = 1",
            name="one_parent",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"))
    quote_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    credit_note_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("credit_notes.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int]
    product_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("products.id", ondelete="SET NULL")
    )
    description: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(String(20))
    qty: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal]
    discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("0"))
    # Snapshot of the rate when the line was written (15 or 0), so history survives rate changes.
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    # Excl. VAT, after discount.
    line_total: Mapped[Decimal]


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (CheckConstraint("amount > 0", name="amount_positive"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    business_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("businesses.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), index=True
    )
    customer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), index=True
    )
    amount: Mapped[Decimal]
    method: Mapped[PaymentMethod] = mapped_column(_enum(PaymentMethod))
    reference: Mapped[str | None] = mapped_column(String(100))
    paid_at: Mapped[date]
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    # Online payments: which provider and its payment id. Unique, so a webhook delivered twice
    # never records the same payment twice.
    provider: Mapped[str | None] = mapped_column(String(20))
    provider_ref: Mapped[str | None] = mapped_column(String(100), unique=True)
