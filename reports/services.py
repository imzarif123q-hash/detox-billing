from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import (
    Case,
    Count,
    DecimalField,
    ExpressionWrapper,
    F,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce, TruncMonth
from django.utils import timezone

from catalog.services import inventory_snapshot, low_stock_products
from clients.models import Client
from invoices.models import Invoice, InvoiceItem
from payments.models import Payment

ZERO = Decimal("0.00")
MONEY = DecimalField(max_digits=18, decimal_places=2)
BALANCE = ExpressionWrapper(F("grand_total") - F("amount_paid"), output_field=MONEY)

Status = Invoice.Status
BILLABLE_STATUSES = [
    Status.SENT,
    Status.PARTIALLY_PAID,
    Status.PAID,
    Status.OVERDUE,
]

AGING_BUCKETS = (
    ("current", "Not yet due"),
    ("d1_30", "1-30 days"),
    ("d31_60", "31-60 days"),
    ("d61_90", "61-90 days"),
    ("d90_plus", "Over 90 days"),
)

RANGE_PRESETS = (
    ("this_month", "This month"),
    ("last_month", "Last month"),
    ("fiscal_year", "Fiscal year (Jul-Jun)"),
    ("this_year", "Calendar year"),
)


def _sum(field):
    return Coalesce(Sum(field), Value(ZERO), output_field=MONEY)


def add_months(value, months):
    index = value.year * 12 + value.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def preset_range(name, today=None):
    today = today or timezone.localdate()
    month_start = today.replace(day=1)
    if name == "last_month":
        return add_months(month_start, -1), month_start - timedelta(days=1)
    if name == "fiscal_year":
        year = today.year if today.month >= 7 else today.year - 1
        return date(year, 7, 1), today
    if name == "this_year":
        return date(today.year, 1, 1), today
    return month_start, today


def _balance_stats(queryset):
    row = queryset.aggregate(
        count=Count("id"), balance=Coalesce(Sum(BALANCE), Value(ZERO), output_field=MONEY)
    )
    return {"count": row["count"], "balance": row["balance"]}


def _percent_change(current, previous):
    if previous <= 0:
        return None
    return ((current - previous) / previous * 100).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )


def _monthly_series(queryset, date_field, value_field, months):
    rows = (
        queryset.filter(**{f"{date_field}__gte": months[0]})
        .order_by()
        .annotate(bucket=TruncMonth(date_field))
        .values("bucket")
        .annotate(total=_sum(value_field))
    )
    totals = {row["bucket"]: row["total"] for row in rows}
    return [totals.get(month, ZERO) for month in months]


def dashboard_data(today=None, *, finance=True):
    today = today or timezone.localdate()
    month_start = today.replace(day=1)
    invoices = Invoice.objects.invoices()
    receivable = Invoice.objects.receivable()

    data = {
        "today": today,
        "month_start": month_start,
        "recent_invoices": invoices.select_related("client").order_by(
            "-issue_date", "-id"
        )[:8],
        "cod_pending": _balance_stats(receivable.filter(is_cod=True)),
        "cod_list": receivable.filter(is_cod=True)
        .select_related("client")
        .order_by("due_date", "id")[:6],
        "draft_count": invoices.filter(status=Status.DRAFT).count(),
        "low_stock": list(low_stock_products(limit=6)),
        "top_products": list(
            InvoiceItem.objects.filter(
                invoice__doc_type=Invoice.DocType.INVOICE,
                invoice__status__in=BILLABLE_STATUSES,
                invoice__issue_date__gte=today - timedelta(days=90),
                product__isnull=False,
            )
            .values("product_id", "product__name", "product__sku", "product__category")
            .annotate(units=Sum("quantity"), revenue=_sum("taxable_value"))
            .order_by("-units", "-revenue")[:6]
        ),
        "show_finance": finance,
    }
    if not finance:
        return data

    billable = Invoice.objects.billable()
    previous_start = add_months(month_start, -1)
    previous_end = min(
        previous_start + timedelta(days=today.day - 1), month_start - timedelta(days=1)
    )
    revenue_month = billable.filter(
        issue_date__gte=month_start, issue_date__lte=today
    ).aggregate(total=_sum("grand_total"))["total"]
    revenue_previous = billable.filter(
        issue_date__gte=previous_start, issue_date__lte=previous_end
    ).aggregate(total=_sum("grand_total"))["total"]
    paid_month = Payment.objects.filter(
        payment_date__gte=month_start, payment_date__lte=today
    ).aggregate(total=_sum("amount"), count=Count("id"))

    data["kpis"] = {
        "total_revenue": billable.aggregate(total=_sum("grand_total"))["total"],
        "revenue_month": revenue_month,
        "revenue_previous": revenue_previous,
        "revenue_change_pct": _percent_change(revenue_month, revenue_previous),
        "unpaid": _balance_stats(receivable),
        "cod_pending": data["cod_pending"],
        "overdue": _balance_stats(invoices.filter(status=Status.OVERDUE)),
        "paid_month": paid_month["total"],
        "paid_month_count": paid_month["count"],
    }

    months = [add_months(month_start, offset) for offset in range(-11, 1)]
    data["chart"] = {
        "labels": [month.strftime("%b %Y") for month in months],
        "billed": [float(v) for v in _monthly_series(billable, "issue_date", "grand_total", months)],
        "collected": [
            float(v)
            for v in _monthly_series(Payment.objects.all(), "payment_date", "amount", months)
        ],
    }
    data["overdue_list"] = (
        invoices.filter(status=Status.OVERDUE)
        .select_related("client")
        .order_by("due_date", "id")[:6]
    )
    data["inventory"] = inventory_snapshot()
    return data


def _invoice_aggregates():
    return {
        "count": Count("id"),
        "subtotal": _sum("subtotal"),
        "discount": _sum("discount_amount"),
        "taxable": _sum("taxable_amount"),
        "vat": _sum("vat_amount"),
        "courier": _sum("courier_charge"),
        "ait": _sum("ait_amount"),
        "total": _sum("grand_total"),
        "paid": _sum("amount_paid"),
    }


def _with_balance(row):
    row["balance"] = row["total"] - row["paid"]
    return row


def _billable_in_range(date_from, date_to):
    return (
        Invoice.objects.billable()
        .filter(issue_date__gte=date_from, issue_date__lte=date_to)
        .select_related("client")
    )


def sales_report(date_from, date_to, *, customer_type="", group="day"):
    invoices = _billable_in_range(date_from, date_to)
    if customer_type:
        invoices = invoices.filter(client__customer_type=customer_type)
    ids = invoices.order_by().values("pk")

    totals = _with_balance(invoices.order_by().aggregate(**_invoice_aggregates()))

    period_key = TruncMonth("issue_date") if group == "month" else F("issue_date")
    periods = [
        _with_balance(row)
        for row in invoices.order_by()
        .annotate(period=period_key)
        .values("period")
        .annotate(**_invoice_aggregates())
        .order_by("period")
    ]

    type_labels = dict(Client.CustomerType.choices)
    by_type = []
    for row in (
        invoices.order_by()
        .values("client__customer_type")
        .annotate(**_invoice_aggregates())
        .order_by("client__customer_type")
    ):
        row["label"] = type_labels.get(row["client__customer_type"], "Other")
        by_type.append(_with_balance(row))

    category_labels = dict(
        __import__("catalog.models", fromlist=["Product"]).Product.Category.choices
    )
    by_category = []
    for row in (
        InvoiceItem.objects.filter(invoice_id__in=ids)
        .values("product__category")
        .annotate(units=Sum("quantity"), revenue=_sum("taxable_value"))
        .order_by("-revenue")
    ):
        row["label"] = category_labels.get(row["product__category"], "Custom / other")
        by_category.append(row)

    payments = Payment.objects.filter(
        payment_date__gte=date_from, payment_date__lte=date_to
    )
    if customer_type:
        payments = payments.filter(invoice__client__customer_type=customer_type)
    method_labels = dict(Payment.Method.choices)
    collections = []
    for row in (
        payments.order_by()
        .values("method")
        .annotate(count=Count("id"), total=_sum("amount"))
        .order_by("-total")
    ):
        row["label"] = method_labels.get(row["method"], row["method"])
        collections.append(row)

    top_clients = list(
        invoices.order_by()
        .values("client_id", "client__name")
        .annotate(count=Count("id"), total=_sum("grand_total"))
        .order_by("-total")[:10]
    )

    return {
        "invoices": invoices.order_by("issue_date", "id"),
        "totals": totals,
        "periods": periods,
        "group": group,
        "by_type": by_type,
        "by_category": by_category,
        "collections": collections,
        "collected_total": sum((row["total"] for row in collections), ZERO),
        "top_clients": top_clients,
    }


def vat_report(date_from, date_to):
    invoices = _billable_in_range(date_from, date_to)
    ids = invoices.order_by().values("pk")

    totals = invoices.order_by().aggregate(
        count=Count("id"),
        taxable=_sum("taxable_amount"),
        vat=_sum("vat_amount"),
        courier=_sum("courier_charge"),
        ait=_sum("ait_amount"),
        total=_sum("grand_total"),
    )

    effective_rate = Case(
        When(invoice__vat_enabled=True, then=F("vat_rate")),
        default=Value(Decimal("0")),
        output_field=DecimalField(max_digits=5, decimal_places=2),
    )
    by_rate = list(
        InvoiceItem.objects.filter(invoice_id__in=ids)
        .annotate(rate=effective_rate)
        .values("rate")
        .annotate(lines=Count("id"), taxable=_sum("taxable_value"), vat=_sum("vat_amount"))
        .order_by("rate")
    )

    monthly = list(
        invoices.order_by()
        .annotate(period=TruncMonth("issue_date"))
        .values("period")
        .annotate(
            count=Count("id"),
            taxable=_sum("taxable_amount"),
            vat=_sum("vat_amount"),
            courier=_sum("courier_charge"),
            total=_sum("grand_total"),
        )
        .order_by("period")
    )

    cancelled = Invoice.objects.invoices().filter(
        status=Status.CANCELLED, issue_date__gte=date_from, issue_date__lte=date_to
    )
    return {
        "register": invoices.order_by("issue_date", "id"),
        "totals": totals,
        "by_rate": by_rate,
        "monthly": monthly,
        "cancelled": cancelled.select_related("client").order_by("issue_date", "id"),
        "cancelled_count": cancelled.count(),
    }


def bucket_for(days_past_due):
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "d1_30"
    if days_past_due <= 60:
        return "d31_60"
    if days_past_due <= 90:
        return "d61_90"
    return "d90_plus"


def aging_report(as_of=None, *, customer_type="", client_id=None):
    as_of = as_of or timezone.localdate()
    queryset = (
        Invoice.objects.receivable()
        .select_related("client")
        .with_balance()
        .filter(balance__gt=0)
        .order_by("client__name", "due_date", "id")
    )
    if customer_type:
        queryset = queryset.filter(client__customer_type=customer_type)
    if client_id:
        queryset = queryset.filter(client_id=client_id)

    keys = [key for key, _ in AGING_BUCKETS]
    totals = {key: ZERO for key in keys}
    clients = {}
    rows = []
    for invoice in queryset:
        due = invoice.due_date or invoice.issue_date
        days = (as_of - due).days
        key = bucket_for(days)
        rows.append(
            {
                "invoice": invoice,
                "client": invoice.client,
                "due_date": due,
                "days": max(days, 0),
                "bucket": key,
                "balance": invoice.balance,
            }
        )
        entry = clients.setdefault(
            invoice.client_id,
            {
                "client": invoice.client,
                "buckets": {k: ZERO for k in keys},
                "total": ZERO,
                "count": 0,
            },
        )
        entry["buckets"][key] += invoice.balance
        entry["total"] += invoice.balance
        entry["count"] += 1
        totals[key] += invoice.balance

    client_rows = sorted(clients.values(), key=lambda entry: entry["total"], reverse=True)
    for entry in client_rows:
        entry["cells"] = [entry["buckets"][key] for key in keys]
    grand_total = sum(totals.values(), ZERO)
    return {
        "as_of": as_of,
        "buckets": AGING_BUCKETS,
        "clients": client_rows,
        "rows": rows,
        "totals": totals,
        "totals_cells": [totals[key] for key in keys],
        "grand_total": grand_total,
        "past_due_total": grand_total - totals["current"],
        "invoice_count": len(rows),
    }
