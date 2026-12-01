import logging
import smtplib
from collections import defaultdict
from dataclasses import dataclass

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core import audit
from core.models import AuditLog, CompanySettings
from core.utils import format_bdt
from invoices.documents import PdfRenderError, send_document_email
from invoices.models import Invoice
from reports.models import ReminderLog

logger = logging.getLogger(__name__)

SEND_ERRORS = (smtplib.SMTPException, OSError)


class ReminderSkipped(Exception):
    pass


@dataclass(frozen=True)
class PendingReminder:
    invoice: Invoice
    threshold: int
    days_overdue: int
    is_final: bool


def reminder_thresholds():
    return sorted({day for day in settings.OVERDUE_REMINDER_DAYS if day > 0})


def pending_reminders(today=None, thresholds=None):
    today = today or timezone.localdate()
    thresholds = reminder_thresholds() if thresholds is None else sorted(thresholds)
    if not thresholds:
        return []

    invoices = list(
        Invoice.objects.invoices()
        .filter(status=Invoice.Status.OVERDUE, due_date__lt=today)
        .select_related("client")
        .order_by("due_date", "id")
    )
    logged = defaultdict(int)
    for invoice_id, threshold in ReminderLog.objects.filter(
        invoice_id__in=[invoice.pk for invoice in invoices]
    ).values_list("invoice_id", "threshold_days"):
        logged[invoice_id] = max(logged[invoice_id], threshold)

    pending = []
    for invoice in invoices:
        days = (today - invoice.due_date).days
        reached = [value for value in thresholds if value <= days]
        if not reached:
            continue
        threshold = max(reached)
        if logged[invoice.pk] >= threshold:
            continue
        pending.append(
            PendingReminder(
                invoice=invoice,
                threshold=threshold,
                days_overdue=days,
                is_final=len(thresholds) > 1 and threshold == thresholds[-1],
            )
        )
    return pending


def reminder_recipient(invoice):
    return invoice.bill_email or invoice.client.email


def reminder_subject(pending):
    prefix = "Final reminder" if pending.is_final else "Payment reminder"
    unit = "day" if pending.days_overdue == 1 else "days"
    return (
        f"{prefix}: invoice {pending.invoice.number} is "
        f"{pending.days_overdue} {unit} overdue"
    )


def reminder_message(pending, company=None):
    company = company or CompanySettings.load()
    invoice = pending.invoice
    name = invoice.bill_contact or invoice.bill_name
    unit = "day" if pending.days_overdue == 1 else "days"
    return (
        f"Dear {name},\n\n"
        f"This is a reminder that invoice {invoice.number} dated "
        f"{invoice.issue_date.strftime('%d/%m/%Y')} for {format_bdt(invoice.grand_total)} "
        f"was due on {invoice.due_date.strftime('%d/%m/%Y')}. The outstanding balance of "
        f"{format_bdt(invoice.balance_due)} is now {pending.days_overdue} {unit} overdue.\n\n"
        "Please settle it using the payment details on the attached invoice and reply with "
        "your transaction ID. If you have already paid, please send us the TrxID so we can "
        "update our records.\n\n"
        f"For any question, contact us on WhatsApp at {company.whatsapp}.\n\n"
        f"Regards,\n{company.name}"
    )


def send_reminder(pending, *, attach_pdf=True):
    invoice = pending.invoice
    to_email = reminder_recipient(invoice)
    if not to_email:
        raise ReminderSkipped("no email address on the invoice or client")

    try:
        with transaction.atomic():
            log = ReminderLog.objects.create(
                invoice=invoice,
                threshold_days=pending.threshold,
                days_overdue=pending.days_overdue,
                balance_due=invoice.balance_due,
                to_email=to_email,
            )
    except IntegrityError as exc:
        raise ReminderSkipped("reminder for this stage was already sent") from exc

    payload = {
        "to_email": to_email,
        "subject": reminder_subject(pending),
        "message": reminder_message(pending),
    }
    try:
        try:
            send_document_email(invoice, attach_pdf=attach_pdf, **payload)
        except PdfRenderError:
            logger.warning("Sending %s reminder without PDF", invoice.number)
            send_document_email(invoice, attach_pdf=False, **payload)
    except SEND_ERRORS:
        log.delete()
        raise

    audit.record(
        AuditLog.Action.EMAIL,
        invoice,
        message=f"Overdue reminder ({pending.days_overdue} days) sent to {to_email}",
    )
    return log
