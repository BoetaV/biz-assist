import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, UploadFile

from app.core.deps import CurrentBusiness, SessionDep
from app.schemas.bank import (
    ImportOut,
    MatchIn,
    MatchManyIn,
    MatchManyOut,
    SuggestionOut,
    TransactionOut,
    TransactionsOut,
    TxnStatus,
)
from app.services import bank as svc
from app.services.bank_statements import MAX_BYTES, StatementError

router = APIRouter(prefix="/bank", tags=["bank"])


def _out(v: svc.TransactionView) -> TransactionOut:
    t, s = v.txn, v.suggestion
    return TransactionOut(
        id=t.id,
        posted_on=t.posted_on,
        description=t.description,
        amount=t.amount,
        status=t.status,
        invoice_id=t.invoice_id,
        invoice_number=v.invoice_number,
        customer_name=v.customer_name,
        suggestion=SuggestionOut(
            invoice_id=s.invoice.id,
            number=s.invoice.number,
            customer_name=s.invoice.customer_name,
            balance=s.invoice.balance,
            confidence=s.confidence,
            reasons=list(s.reasons),
        )
        if s
        else None,
    )


@router.post("/imports", response_model=ImportOut, status_code=201)
async def upload(file: UploadFile, ctx: CurrentBusiness, session: SessionDep) -> ImportOut:
    data = await file.read(MAX_BYTES + 1)
    try:
        imp = await svc.import_statement(session, ctx, file.filename or "statement", data)
    except StatementError as exc:
        raise HTTPException(422, exc.message) from None
    except svc.BankError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return ImportOut.model_validate(imp)


@router.get("/imports", response_model=list[ImportOut])
async def imports(ctx: CurrentBusiness, session: SessionDep) -> list[ImportOut]:
    return [ImportOut.model_validate(i) for i in await svc.list_imports(session, ctx.business_id)]


@router.get("/transactions", response_model=TransactionsOut)
async def transactions(
    ctx: CurrentBusiness,
    session: SessionDep,
    status: Annotated[TxnStatus, Query()] = "review",
) -> TransactionsOut:
    views, counts = await svc.list_transactions(session, ctx.business_id, status)
    return TransactionsOut(items=[_out(v) for v in views], counts=counts)


async def _one(session: SessionDep, ctx: CurrentBusiness, txn_id: uuid.UUID) -> TransactionOut:
    txn = await svc.get_txn(session, ctx, txn_id)
    number, customer = (
        await svc.invoice_label(session, txn.invoice_id) if txn.invoice_id else (None, None)
    )
    return _out(svc.TransactionView(txn, None, number, customer))


@router.post("/transactions/{txn_id}/match", response_model=TransactionOut)
async def match(
    txn_id: uuid.UUID, data: MatchIn, ctx: CurrentBusiness, session: SessionDep
) -> TransactionOut:
    try:
        await svc.match(session, ctx, txn_id, data.invoice_id)
    except svc.BankError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await _one(session, ctx, txn_id)


@router.post("/transactions/match", response_model=MatchManyOut)
async def match_many(data: MatchManyIn, ctx: CurrentBusiness, session: SessionDep) -> MatchManyOut:
    result = await svc.match_many(session, ctx, data.items)
    return MatchManyOut(
        matched=result.matched,
        failed=[{"transaction_id": str(t), "error": e} for t, e in result.failed],
    )


@router.post("/transactions/{txn_id}/unmatch", response_model=TransactionOut)
async def unmatch(txn_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> TransactionOut:
    try:
        await svc.unmatch(session, ctx, txn_id)
    except svc.BankError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await _one(session, ctx, txn_id)


@router.post("/transactions/{txn_id}/ignore", response_model=TransactionOut)
async def ignore(txn_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> TransactionOut:
    try:
        await svc.set_ignored(session, ctx, txn_id, True)
    except svc.BankError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await _one(session, ctx, txn_id)


@router.post("/transactions/{txn_id}/restore", response_model=TransactionOut)
async def restore(txn_id: uuid.UUID, ctx: CurrentBusiness, session: SessionDep) -> TransactionOut:
    try:
        await svc.set_ignored(session, ctx, txn_id, False)
    except svc.BankError as exc:
        raise HTTPException(exc.status_code, exc.message) from None
    return await _one(session, ctx, txn_id)
