from fastapi import APIRouter

from app.api.v1 import (
    accounting,
    ai,
    auth,
    bank,
    billing,
    business,
    credit_notes,
    customers,
    debtors,
    deliveries,
    invoices,
    payments,
    products,
    public,
    quotes,
    refunds,
    reports,
    team,
    webhooks,
    whatsapp,
)

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(auth.router)
api_router.include_router(business.router)
api_router.include_router(customers.router)
api_router.include_router(products.router)
api_router.include_router(quotes.router)
api_router.include_router(invoices.router)
api_router.include_router(credit_notes.router)
api_router.include_router(debtors.router)
api_router.include_router(reports.router)
api_router.include_router(ai.router)
api_router.include_router(whatsapp.router)
api_router.include_router(webhooks.router)
api_router.include_router(public.router)
api_router.include_router(payments.router)
api_router.include_router(billing.router)
api_router.include_router(team.router)
api_router.include_router(bank.router)
api_router.include_router(accounting.router)
api_router.include_router(deliveries.router)
api_router.include_router(refunds.router)
