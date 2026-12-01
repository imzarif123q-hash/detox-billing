from decimal import Decimal

from django.apps import apps
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce

ZERO = Decimal("0.00")
DOC_INVOICE = "invoice"
NON_BILLABLE_STATUSES = ("draft", "cancelled")
STATUS_OVERDUE = "overdue"

_MONEY = DecimalField(max_digits=14, decimal_places=2)


def _invoice_model():
    return apps.get_model("invoices", "Invoice")


def _payment_model():
    return apps.get_model("payments", "Payment")


def _billable_invoices(client):
    return (
        _invoice_model()
        .objects.filter(client=client, doc_type=DOC_INVOICE)
        .exclude(status__in=NON_BILLABLE_STATUSES)
    )


def _client_payments(client):
    return (
        _payment_model()
        .objects.filter(invoice__client=client, invoice__doc_type=DOC_INVOICE)
        .exclude(invoice__status__in=NON_BILLABLE_STATUSES)
    )


def _total(queryset, field):
    return queryset.aggregate(
        total=Coalesce(Sum(field), Value(ZERO), output_field=_MONEY)
    )["total"]


def client_summary(client):
    invoices = _billable_invoices(client)
    billed = _total(invoices, "grand_total")
    paid = _total(_client_payments(client), "amount")
    overdue_rows = invoices.filter(status=STATUS_OVERDUE).annotate(
        paid_total=Coalesce(Sum("payments__amount"), Value(ZERO), output_field=_MONEY)
    )
    overdue = sum((row.grand_total - row.paid_total for row in overdue_rows), ZERO)
    outstanding = client.opening_balance + billed - paid
    credit_available = None
    if client.credit_limit is not None:
        credit_available = client.credit_limit - outstanding
    return {
        "opening_balance": client.opening_balance,
        "billed": billed,
        "paid": paid,
        "outstanding": outstanding,
        "overdue": overdue,
        "invoice_count": invoices.count(),
        "credit_limit": client.credit_limit,
        "credit_available": credit_available,
        "over_limit": credit_available is not None and credit_available < 0,
    }


def recent_documents(client, limit=10):
    return _invoice_model().objects.filter(client=client).order_by("-issue_date", "-id")[
        :limit
    ]


def client_ledger(client, date_from=None, date_to=None):
    invoices = _billable_invoices(client)
    payments = _client_payments(client).select_related("invoice")

    opening = client.opening_balance
    if date_from:
        opening += _total(invoices.filter(issue_date__lt=date_from), "grand_total")
        opening -= _total(payments.filter(payment_date__lt=date_from), "amount")
        invoices = invoices.filter(issue_date__gte=date_from)
        payments = payments.filter(payment_date__gte=date_from)
    if date_to:
        invoices = invoices.filter(issue_date__lte=date_to)
        payments = payments.filter(payment_date__lte=date_to)

    entries = []
    for invoice in invoices:
        entries.append(
            {
                "date": invoice.issue_date,
                "order": 0,
                "kind": "invoice",
                "reference": invoice.number,
                "details": "Invoice",
                "debit": invoice.grand_total,
                "credit": ZERO,
                "object": invoice,
            }
        )
    for payment in payments:
        details = payment.get_method_display()
        if payment.transaction_id:
            details = f"{details}, TrxID {payment.transaction_id}"
        entries.append(
            {
                "date": payment.payment_date,
                "order": 1,
                "kind": "payment",
                "reference": payment.invoice.number,
                "details": details,
                "debit": ZERO,
                "credit": payment.amount,
                "object": payment,
            }
        )

    entries.sort(key=lambda row: (row["date"], row["order"], row["reference"]))
    balance = opening
    for row in entries:
        balance = balance + row["debit"] - row["credit"]
        row["balance"] = balance

    return {
        "opening_balance": opening,
        "entries": entries,
        "total_debit": sum((row["debit"] for row in entries), ZERO),
        "total_credit": sum((row["credit"] for row in entries), ZERO),
        "closing_balance": balance,
        "date_from": date_from,
        "date_to": date_to,
    }


def courier_rates_for(client, company):
    if client.delivery_zone == client.Zone.INSIDE:
        return {
            "standard": company.courier_inside_dhaka_standard,
            "express": company.courier_inside_dhaka_express,
        }
    return {
        "standard": company.courier_outside_dhaka_standard,
        "express": company.courier_outside_dhaka_express,
    }
