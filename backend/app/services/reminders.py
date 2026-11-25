"""Payment reminders.

Each business has a few rules ("3 days before due", "7 days after"...). Once a day the worker
calls `plan_reminders`, which creates a reminder for every open invoice whose rule date has
arrived. Reminders are then sent by the owner from the Debtors page (a tap opens WhatsApp with
the message filled in). Automatic sending through the WhatsApp Business API is milestone 7.

POPIA / WhatsApp policy: a WhatsApp reminder is only prepared for customers who have agreed
to WhatsApp messages; otherwise the reminder is recorded as skipped with the reason.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.deps import BusinessContext
from app.models import (
    Business,
    Invoice,
    InvoiceStatus,
    Reminder,
    ReminderChannel,
    ReminderRule,
    ReminderStatus,
    ReminderTone,
)
from app.services import audit
from app.services.formatting import format_date, format_zar

# Rules a new business starts with (days relative to the due date).
DEFAULT_RULES: list[tuple[int, ReminderTone]] = [
    (-3, ReminderTone.friendly),
    (7, ReminderTone.firm),
    (30, ReminderTone.final),
]
_OPEN = (InvoiceStatus.sent, InvoiceStatus.partially_paid)

_env = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parent.parent / "templates" / "messages"),
    autoescape=False,  # noqa: S701 - plain-text WhatsApp messages, never rendered as HTML
    trim_blocks=True,
    lstrip_blocks=True,
)


class ReminderError(Exception):
    def __init__(self, message: str, status_code: int = 409) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def render_message(business: Business, invoice: Invoice, tone: ReminderTone, today: date) -> str:
    customer = invoice.customer
    first = (customer.contact_person or customer.name).split()[0]
    bank: dict[str, Any] | None = business.bank_details
    text = _env.get_template(f"reminder_{tone.value}.txt").render(
        first_name=first,
        business_name=business.trading_name or business.name,
        number=invoice.number,
        balance=format_zar(invoice.balance),
        due_date=format_date(invoice.due_date),
        days_overdue=max(0, (today - invoice.due_date).days),
        days_until_due=max(0, (invoice.due_date - today).days),
        bank=bank,
    )
    # Collapse the blank lines left by template blocks.
    return "\n".join(line for line in text.splitlines() if line.strip()).replace(chr(0xA0), " ")


def _skip_reason(invoice: Invoice, channel: ReminderChannel) -> str | None:
    c = invoice.customer
    if channel is ReminderChannel.whatsapp:
        if not c.phone_whatsapp:
            return "No WhatsApp number"
        if not c.whatsapp_opt_in:
            return "Hasn't agreed to WhatsApp messages"
    elif not c.email:
        return "No email address"
    return None


# --- rules ----------------------------------------------------------------------------


async def get_rules(session: AsyncSession, business_id: uuid.UUID) -> list[ReminderRule]:
    rules = list(
        (
            await session.execute(
                select(ReminderRule)
                .where(ReminderRule.business_id == business_id)
                .order_by(ReminderRule.days_offset)
            )
        ).scalars()
    )
    if not rules:
        rules = [
            ReminderRule(
                business_id=business_id,
                days_offset=d,
                tone=t,
                channel=ReminderChannel.whatsapp,
                active=True,
            )
            for d, t in DEFAULT_RULES
        ]
        session.add_all(rules)
        await session.commit()
    return rules


async def replace_rules(
    session: AsyncSession, ctx: BusinessContext, rules: list[dict[str, Any]]
) -> list[ReminderRule]:
    """Replace the business's rules. Existing rules keep their id when their offset matches,
    so reminders already sent under them aren't sent again."""
    existing = {r.days_offset: r for r in await get_rules(session, ctx.business_id)}
    keep: set[int] = set()
    for data in rules:
        offset = int(data["days_offset"])
        keep.add(offset)
        rule = existing.get(offset)
        if rule is None:
            rule = ReminderRule(business_id=ctx.business_id, days_offset=offset)
            session.add(rule)
        rule.tone = data["tone"]
        rule.channel = data["channel"]
        rule.active = data["active"]
    for offset, rule in existing.items():
        if offset not in keep:
            await session.delete(rule)
    audit.record(
        session,
        action="reminder_rules.updated",
        entity_type="business",
        entity_id=ctx.business_id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()
    return await get_rules(session, ctx.business_id)


# --- planning -------------------------------------------------------------------------


async def plan_reminders(session: AsyncSession, business: Business, today: date) -> int:
    """Create due reminders for one business. Idempotent: safe to run any number of times."""
    rules = [r for r in await get_rules(session, business.id) if r.active]
    if not rules:
        return 0
    invoices = list(
        (
            await session.execute(
                select(Invoice)
                .where(
                    Invoice.business_id == business.id,
                    Invoice.status.in_(_OPEN),
                    Invoice.balance > 0,
                )
                .options(selectinload(Invoice.customer))
            )
        ).scalars()
    )
    if not invoices:
        return 0
    already = set(
        (
            await session.execute(
                select(Reminder.invoice_id, Reminder.rule_id).where(
                    Reminder.business_id == business.id, Reminder.rule_id.is_not(None)
                )
            )
        ).tuples()
    )
    created = 0
    for inv in invoices:
        # Only the latest rule the invoice has reached: a 40-day-late invoice gets the final
        # reminder, not all three at once. No "too old" cut-off: old debt is exactly what a
        # business that has just started using the app needs to chase.
        due_rules = [r for r in rules if inv.due_date + timedelta(days=r.days_offset) <= today]
        if not due_rules:
            continue
        rule = max(due_rules, key=lambda r: r.days_offset)
        if (inv.id, rule.id) in already:
            continue
        reason = _skip_reason(inv, rule.channel)
        session.add(
            Reminder(
                business_id=business.id,
                invoice_id=inv.id,
                customer_id=inv.customer_id,
                rule_id=rule.id,
                channel=rule.channel,
                tone=rule.tone,
                status=ReminderStatus.skipped if reason else ReminderStatus.due,
                skip_reason=reason,
                message=render_message(business, inv, rule.tone, today),
            )
        )
        created += 1
    await session.commit()
    return created


async def remind_now(
    session: AsyncSession, ctx: BusinessContext, invoice: Invoice, today: date
) -> Reminder:
    """A reminder the owner asks for by hand (tone chosen from how late the invoice is)."""
    if invoice.status not in _OPEN or invoice.balance <= 0:
        raise ReminderError("Only unpaid sent invoices can be chased.")
    late = (today - invoice.due_date).days
    tone = (
        ReminderTone.final
        if late > 30
        else ReminderTone.firm
        if late > 7
        else ReminderTone.friendly
    )
    reminder = Reminder(
        business_id=ctx.business_id,
        invoice_id=invoice.id,
        customer_id=invoice.customer_id,
        rule_id=None,
        channel=ReminderChannel.whatsapp,
        tone=tone,
        status=ReminderStatus.due,
        message=render_message(ctx.business, invoice, tone, today),
    )
    # The owner is choosing to send it themselves, so no consent block here, but we say so.
    reminder.skip_reason = _skip_reason(invoice, ReminderChannel.whatsapp)
    session.add(reminder)
    audit.record(
        session,
        action="reminder.created",
        entity_type="invoice",
        entity_id=invoice.id,
        business_id=ctx.business_id,
        user_id=ctx.user.id,
    )
    await session.commit()
    await session.refresh(reminder)
    return reminder


async def list_reminders(
    session: AsyncSession, ctx: BusinessContext, status: ReminderStatus | None
) -> list[tuple[Reminder, Invoice]]:
    stmt = (
        select(Reminder, Invoice)
        .join(Invoice, Invoice.id == Reminder.invoice_id)
        .where(Reminder.business_id == ctx.business_id)
        .options(selectinload(Invoice.customer))
        .order_by(Reminder.created_at.desc())
        .limit(200)
    )
    if status:
        stmt = stmt.where(Reminder.status == status)
    return [(r, i) for r, i in await session.execute(stmt)]


async def mark(
    session: AsyncSession, ctx: BusinessContext, reminder_id: uuid.UUID, status: ReminderStatus
) -> Reminder:
    reminder = (
        await session.execute(
            select(Reminder).where(
                Reminder.id == reminder_id, Reminder.business_id == ctx.business_id
            )
        )
    ).scalar_one_or_none()
    if reminder is None:
        raise ReminderError("Reminder not found", 404)
    reminder.status = status
    reminder.sent_at = datetime.now(UTC) if status is ReminderStatus.sent else None
    if status is ReminderStatus.skipped and not reminder.skip_reason:
        reminder.skip_reason = "Skipped by you"
    await session.commit()
    await session.refresh(reminder)
    return reminder


async def plan_all_businesses(session: AsyncSession, today: date) -> int:
    """Worker entry point: plan reminders for every business."""
    total = 0
    for business in (await session.execute(select(Business))).scalars():
        total += await plan_reminders(session, business, today)
    return total
