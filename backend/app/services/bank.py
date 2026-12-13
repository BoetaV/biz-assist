"""Bank statement import and matching (milestone 11).

Upload a statement -> its deposits land in "review" with a suggested invoice each ->
the owner confirms (an EFT payment is recorded on that invoice), picks another invoice,
or ignores the line. Debits are skipped: Biz-Assist doesn't track expenses.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import BusinessContext
from app.models import (
    BankImport,
    BankTransaction,
    Customer,
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentMethod,
)
from app.schemas.document import PaymentIn
from app.services import audit, documents, plans
from app.services.bank_matching import OpenInvoice, Suggestion, suggest
from app.services.bank_statements import fingerprints, parse_statement

STATUSES = ("review", "matched", "ignored")


class BankError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


async def import_statement(
    session: AsyncSession, ctx: BusinessContext, filename: str, data: bytes
) -> BankImport:
    plans.check_bank_import(ctx.business)
    parsed = parse_statement(data)  # raises StatementError
    credits = [line for line in parsed.lines if line.amount > 0]
    prints = fingerprints(credits)
    existing = set(
        (
            await session.execute(
                select(BankTransaction.fingerprint).where(
                    BankTransaction.business_id == ctx.business_id,
                    BankTransaction.fingerprint.in_(prints),
                )
            )
        ).scalars()
    )
    imp = BankImport(
        business_id=ctx.business_id,
        filename=filename[:255] or "statement",
        format=parsed.format,
        added=0,
        duplicates=0,
        debits_skipped=len(parsed.lines) - len(credits),
        rows_skipped=parsed.skipped_rows,
        uploaded_by=ctx.user.id,
    )
    session.add(imp)
    await session.flush()
    for line, fp in zip(credits, prints, strict=True):
        if fp in existing:
            imp.duplicates += 1
            continue
        existing.add(fp)
        session.add(
            BankTransaction(
                business_id=ctx.business_id,
                import_id=imp.id,
                posted_on=line.posted_on,
                description=line.description,
                amount=line.amount,
                fingerprint=fp,
                status="review",
            )
        )
        imp.added += 1
    audit.record(
        session,
        action="bank.imported",
        entity_type="bank_import",
        entity_id=imp.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
        data={"added": imp.added, "duplicates": imp.duplicates},
    )
    try:
        await session.commit()
    except IntegrityError:  # the same statement uploaded twice at once
        await session.rollback()
        raise BankError("This statement is already being imported. Refresh in a moment.") from None
    await session.refresh(imp)
    return imp


async def list_imports(session: AsyncSession, business_id: uuid.UUID) -> list[BankImport]:
    return list(
        (
            await session.execute(
                select(BankImport)
                .where(BankImport.business_id == business_id)
                .order_by(BankImport.created_at.desc())
                .limit(20)
            )
        ).scalars()
    )


async def open_invoices(session: AsyncSession, business_id: uuid.UUID) -> list[OpenInvoice]:
    rows = (
        await session.execute(
            select(Invoice, Customer.name)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(
                Invoice.business_id == business_id,
                Invoice.status.in_([InvoiceStatus.sent, InvoiceStatus.partially_paid]),
                Invoice.balance > 0,
            )
        )
    ).all()
    return [
        OpenInvoice(
            id=inv.id,
            number=inv.number or "",
            customer_name=name,
            balance=inv.balance,
            total=inv.total,
        )
        for inv, name in rows
    ]


@dataclass
class TransactionView:
    txn: BankTransaction
    suggestion: Suggestion | None
    invoice_number: str | None
    customer_name: str | None


async def list_transactions(
    session: AsyncSession, business_id: uuid.UUID, status: str
) -> tuple[list[TransactionView], dict[str, int]]:
    # A payment deleted from the invoice frees its deposit: back to review.
    await session.execute(
        update(BankTransaction)
        .where(
            BankTransaction.business_id == business_id,
            BankTransaction.status == "matched",
            BankTransaction.payment_id.is_(None),
        )
        .values(status="review", invoice_id=None, resolved_by=None, resolved_at=None)
    )
    await session.commit()
    txns = list(
        (
            await session.execute(
                select(BankTransaction)
                .where(BankTransaction.business_id == business_id, BankTransaction.status == status)
                .order_by(BankTransaction.posted_on.desc(), BankTransaction.created_at)
                .limit(500)
            )
        ).scalars()
    )
    counts = {
        s: int(c)
        for s, c in (
            await session.execute(
                select(BankTransaction.status, func.count())
                .where(BankTransaction.business_id == business_id)
                .group_by(BankTransaction.status)
            )
        ).all()
    }
    views: list[TransactionView] = []
    if status == "review":
        # Suggestions are worked out fresh: invoices get paid and issued between visits.
        invoices = await open_invoices(session, business_id)
        views = [
            TransactionView(t, suggest(t.description, t.amount, invoices), None, None) for t in txns
        ]
    else:
        ids = {t.invoice_id for t in txns if t.invoice_id}
        labels = {
            i: (n, c)
            for i, n, c in (
                await session.execute(
                    select(Invoice.id, Invoice.number, Customer.name)
                    .join(Customer, Customer.id == Invoice.customer_id)
                    .where(Invoice.id.in_(ids))
                )
            ).all()
        }
        views = [
            TransactionView(
                t, None, *(labels.get(t.invoice_id, (None, None)) if t.invoice_id else (None, None))
            )
            for t in txns
        ]
    return views, {s: counts.get(s, 0) for s in STATUSES}


async def get_txn(
    session: AsyncSession, ctx: BusinessContext, txn_id: uuid.UUID, *, lock: bool = False
) -> BankTransaction:
    stmt = select(BankTransaction).where(
        BankTransaction.id == txn_id, BankTransaction.business_id == ctx.business_id
    )
    if lock:
        stmt = stmt.with_for_update()
    txn = await session.scalar(stmt)
    if txn is None:
        raise BankError("Transaction not found.", 404)
    return txn


def _resolve(txn: BankTransaction, ctx: BusinessContext, status: str) -> None:
    txn.status = status
    txn.resolved_by = ctx.user.id
    txn.resolved_at = datetime.now(UTC)


async def match(
    session: AsyncSession, ctx: BusinessContext, txn_id: uuid.UUID, invoice_id: uuid.UUID
) -> BankTransaction:
    """Record the deposit as an EFT payment on the invoice."""
    txn = await get_txn(session, ctx, txn_id, lock=True)
    if txn.status != "review":
        raise BankError("This deposit has already been dealt with.")
    try:
        invoice = await documents.get_invoice(session, ctx, invoice_id, lock=True)
    except documents.NotFoundError:
        raise BankError("Invoice not found.", 404) from None
    try:
        payment = documents.add_payment(
            session,
            ctx,
            invoice,
            PaymentIn(
                amount=txn.amount,
                method=PaymentMethod.eft,
                reference=(txn.description or "Bank deposit")[:100],
                paid_at=txn.posted_on,
            ),
        )
    except documents.DocumentError as exc:
        raise BankError(exc.message, exc.status_code) from None
    await session.flush()
    txn.invoice_id = invoice.id
    txn.payment_id = payment.id
    _resolve(txn, ctx, "matched")
    await session.commit()
    return txn


@dataclass
class BulkResult:
    matched: int
    failed: list[tuple[uuid.UUID, str]]


async def match_many(
    session: AsyncSession, ctx: BusinessContext, pairs: list[tuple[uuid.UUID, uuid.UUID]]
) -> BulkResult:
    result = BulkResult(0, [])
    for txn_id, invoice_id in pairs:
        try:
            await match(session, ctx, txn_id, invoice_id)
            result.matched += 1
        except BankError as exc:
            await session.rollback()
            result.failed.append((txn_id, exc.message))
    return result


async def unmatch(
    session: AsyncSession, ctx: BusinessContext, txn_id: uuid.UUID
) -> BankTransaction:
    """Undo a match: the payment it recorded is deleted and the deposit goes back to review."""
    txn = await get_txn(session, ctx, txn_id, lock=True)
    if txn.status != "matched":
        raise BankError("This deposit isn't matched.")
    if txn.invoice_id and txn.payment_id:
        payment = await session.get(Payment, txn.payment_id)
        if payment is not None:
            try:
                await documents.delete_payment(session, ctx, txn.invoice_id, txn.payment_id)
            except documents.NotFoundError:
                pass  # already gone
            except documents.DocumentError as exc:  # part of it was refunded
                raise BankError(exc.message, exc.status_code) from None
    txn = await get_txn(session, ctx, txn_id, lock=True)
    txn.invoice_id = txn.payment_id = None
    txn.status, txn.resolved_by, txn.resolved_at = "review", None, None
    await session.commit()
    return txn


async def set_ignored(
    session: AsyncSession, ctx: BusinessContext, txn_id: uuid.UUID, ignored: bool
) -> BankTransaction:
    txn = await get_txn(session, ctx, txn_id, lock=True)
    if ignored and txn.status != "review":
        raise BankError("Only deposits waiting for review can be ignored.")
    if not ignored and txn.status != "ignored":
        raise BankError("This deposit isn't ignored.")
    if ignored:
        _resolve(txn, ctx, "ignored")
    else:
        txn.status, txn.resolved_by, txn.resolved_at = "review", None, None
    await session.commit()
    return txn


async def invoice_label(
    session: AsyncSession, invoice_id: uuid.UUID
) -> tuple[str | None, str | None]:
    row = (
        await session.execute(
            select(Invoice.number, Customer.name)
            .join(Customer, Customer.id == Invoice.customer_id)
            .where(Invoice.id == invoice_id)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)
