"""Gap-free, per-business document numbers (INV-000123, QUO-000045).

The sequence row is locked with SELECT ... FOR UPDATE and incremented in the caller's
transaction. If issuing fails and the transaction rolls back, so does the increment, and
concurrent issues for the same business queue on the lock instead of colliding.
"""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Business, DocumentKind, DocumentSequence


def format_number(prefix: str, value: int) -> str:
    return f"{prefix}-{value:06d}"


async def next_number(session: AsyncSession, business: Business, kind: DocumentKind) -> str:
    stmt = (
        select(DocumentSequence)
        .where(DocumentSequence.business_id == business.id, DocumentSequence.kind == kind)
        .with_for_update()
    )
    seq = (await session.execute(stmt)).scalar_one_or_none()
    if seq is None:
        # First document of this kind: create the row. Two first-ever issues racing both try
        # to insert; the loser's savepoint rolls back and it then waits on the winner's lock.
        try:
            async with session.begin_nested():
                session.add(DocumentSequence(business_id=business.id, kind=kind, next_value=1))
        except IntegrityError:
            pass
        seq = (await session.execute(stmt)).scalar_one()

    value = seq.next_value
    seq.next_value = value + 1
    prefix = {
        DocumentKind.invoice: business.invoice_prefix,
        DocumentKind.quote: business.quote_prefix,
        DocumentKind.credit_note: business.credit_note_prefix,
        DocumentKind.delivery_note: "DN",
    }[kind]
    return format_number(prefix, value)
