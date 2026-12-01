from django.core.paginator import Paginator
from django.utils import timezone
from django.views.generic import TemplateView

from accounts.permissions import FinanceRequiredMixin, StaffRequiredMixin
from clients.models import Client
from core import audit
from core.mixins import parse_date_param
from core.models import AuditLog
from invoices.models import Invoice
from invoices.views import sync_overdue
from reports.exports import Sheet, csv_response, xlsx_response
from reports.services import (
    RANGE_PRESETS,
    aging_report,
    dashboard_data,
    preset_range,
    sales_report,
    vat_report,
)

PAGE_SIZE = 50


class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "reports/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        sync_overdue()
        context.update(
            dashboard_data(finance=self.request.user.can_manage_finance)
        )
        return context


class ReportIndexView(FinanceRequiredMixin, TemplateView):
    template_name = "reports/index.html"


class ReportView(FinanceRequiredMixin, TemplateView):
    title = ""
    slug = ""
    uses_dates = True

    def build(self):
        raise NotImplementedError

    def sheets(self, report):
        raise NotImplementedError

    def meta_lines(self):
        company = self.request.user and self.request.company_name
        lines = [f"{company}: {self.title}"]
        if self.uses_dates:
            lines.append(
                f"Period: {self.date_from:%d/%m/%Y} to {self.date_to:%d/%m/%Y}"
            )
        lines.append(f"Generated: {timezone.localtime():%d/%m/%Y %I:%M %p}")
        return lines

    def resolve_dates(self):
        params = self.request.GET
        today = timezone.localdate()
        preset = params.get("range")
        default_from, default_to = preset_range(preset, today)
        date_from = parse_date_param(params.get("from")) or default_from
        date_to = parse_date_param(params.get("to")) or default_to
        if date_from > date_to:
            date_from, date_to = date_to, date_from
        self.active_range = preset if preset in dict(RANGE_PRESETS) else ""
        return date_from, date_to

    def paginate(self, rows):
        return Paginator(rows, PAGE_SIZE).get_page(self.request.GET.get("page"))

    def get(self, request, *args, **kwargs):
        from core.models import CompanySettings

        request.company_name = CompanySettings.load().name
        self.active_range = ""
        if self.uses_dates:
            self.date_from, self.date_to = self.resolve_dates()
        self.report = self.build()

        export = request.GET.get("export")
        if export in ("csv", "xlsx"):
            return self.export(export)
        return super().get(request, *args, **kwargs)

    def export(self, kind):
        sheets = self.sheets(self.report)
        for sheet in sheets:
            sheet.meta = self.meta_lines()
        stamp = (
            f"{self.date_from:%Y%m%d}-{self.date_to:%Y%m%d}"
            if self.uses_dates
            else timezone.localdate().strftime("%Y%m%d")
        )
        filename = f"{self.slug}-{stamp}.{kind}"
        audit.record(
            AuditLog.Action.EXPORT,
            message=f"{self.title} {kind.upper()} export ({stamp})",
        )
        if kind == "csv":
            return csv_response(filename, sheets[0])
        return xlsx_response(filename, sheets)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET.copy()
        for key in ("export", "page"):
            params.pop(key, None)
        context.update(
            title=self.title,
            report=self.report,
            filters=self.request.GET,
            querystring=params.urlencode(),
            customer_types=Client.CustomerType.choices,
        )
        if self.uses_dates:
            context.update(
                date_from=self.date_from,
                date_to=self.date_to,
                presets=RANGE_PRESETS,
                active_range=self.active_range,
            )
        return context


def _customer_type(params):
    value = params.get("type", "")
    return value if value in Client.CustomerType.values else ""


class SalesReportView(ReportView):
    template_name = "reports/sales.html"
    title = "Sales report"
    slug = "sales-report"

    def build(self):
        self.customer_type = _customer_type(self.request.GET)
        self.group = "month" if self.request.GET.get("group") == "month" else "day"
        return sales_report(
            self.date_from,
            self.date_to,
            customer_type=self.customer_type,
            group=self.group,
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_obj"] = self.paginate(self.report["invoices"])
        context["group"] = self.group
        context["customer_type"] = self.customer_type
        return context

    def sheets(self, report):
        totals = report["totals"]
        invoice_rows = [
            [
                invoice.issue_date,
                invoice.number,
                invoice.bill_name,
                invoice.client.get_customer_type_display(),
                invoice.get_status_display(),
                invoice.subtotal,
                invoice.discount_amount,
                invoice.taxable_amount,
                invoice.vat_amount,
                invoice.courier_charge,
                invoice.ait_amount,
                invoice.grand_total,
                invoice.amount_paid,
                invoice.balance_due,
                invoice.is_cod,
            ]
            for invoice in report["invoices"]
        ]
        invoices = Sheet(
            title="Invoices",
            headers=[
                "Date", "Invoice no.", "Client", "Customer type", "Status",
                "Subtotal", "Discount", "Taxable value", "VAT", "Courier charge",
                "AIT", "Total", "Paid", "Balance", "COD",
            ],
            rows=invoice_rows,
            money=tuple(range(5, 14)),
            dates=(0,),
            totals=[
                "Total", "", "", "", "",
                totals["subtotal"], totals["discount"], totals["taxable"],
                totals["vat"], totals["courier"], totals["ait"],
                totals["total"], totals["paid"], totals["balance"], "",
            ],
        )
        periods = Sheet(
            title="By period",
            headers=[
                "Period", "Invoices", "Subtotal", "Discount", "Taxable value",
                "VAT", "Courier charge", "Total", "Paid", "Balance",
            ],
            rows=[
                [
                    row["period"], row["count"], row["subtotal"], row["discount"],
                    row["taxable"], row["vat"], row["courier"], row["total"],
                    row["paid"], row["balance"],
                ]
                for row in report["periods"]
            ],
            money=tuple(range(2, 10)),
            integers=(1,),
            dates=(0,),
        )
        categories = Sheet(
            title="By category",
            headers=["Category", "Units", "Revenue (excl. VAT)"],
            rows=[
                [row["label"], row["units"], row["revenue"]]
                for row in report["by_category"]
            ],
            money=(2,),
            integers=(1,),
        )
        collections = Sheet(
            title="Collections",
            headers=["Method", "Payments", "Amount"],
            rows=[
                [row["label"], row["count"], row["total"]]
                for row in report["collections"]
            ],
            money=(2,),
            integers=(1,),
            totals=["Total", "", report["collected_total"]],
        )
        return [invoices, periods, categories, collections]


class VatReportView(ReportView):
    template_name = "reports/vat.html"
    title = "VAT summary"
    slug = "vat-summary"

    def build(self):
        return vat_report(self.date_from, self.date_to)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_obj"] = self.paginate(self.report["register"])
        return context

    def sheets(self, report):
        totals = report["totals"]
        register = Sheet(
            title="VAT register",
            headers=[
                "Date", "Invoice no.", "Client", "Client BIN", "Client TIN",
                "Taxable value", "VAT", "Courier charge", "AIT", "Invoice total",
                "Status",
            ],
            rows=[
                [
                    invoice.issue_date,
                    invoice.number,
                    invoice.bill_name,
                    invoice.bill_bin,
                    invoice.bill_tin,
                    invoice.taxable_amount,
                    invoice.vat_amount,
                    invoice.courier_charge,
                    invoice.ait_amount,
                    invoice.grand_total,
                    invoice.get_status_display(),
                ]
                for invoice in report["register"]
            ],
            money=(5, 6, 7, 8, 9),
            dates=(0,),
            totals=[
                "Total", "", "", "", "",
                totals["taxable"], totals["vat"], totals["courier"],
                totals["ait"], totals["total"], "",
            ],
        )
        by_rate = Sheet(
            title="By VAT rate",
            headers=["VAT rate %", "Lines", "Taxable value", "VAT"],
            rows=[
                [row["rate"], row["lines"], row["taxable"], row["vat"]]
                for row in report["by_rate"]
            ],
            money=(2, 3),
            integers=(1,),
        )
        monthly = Sheet(
            title="Monthly",
            headers=["Month", "Invoices", "Taxable value", "VAT", "Courier charge", "Total"],
            rows=[
                [
                    row["period"], row["count"], row["taxable"], row["vat"],
                    row["courier"], row["total"],
                ]
                for row in report["monthly"]
            ],
            money=(2, 3, 4, 5),
            integers=(1,),
            dates=(0,),
        )
        cancelled = Sheet(
            title="Cancelled",
            headers=["Date", "Invoice no.", "Client", "Total", "Reason"],
            rows=[
                [
                    invoice.issue_date,
                    invoice.number,
                    invoice.bill_name,
                    invoice.grand_total,
                    invoice.cancel_reason,
                ]
                for invoice in report["cancelled"]
            ],
            money=(3,),
            dates=(0,),
        )
        return [register, by_rate, monthly, cancelled]


class AgingReportView(ReportView):
    template_name = "reports/aging.html"
    title = "Aging receivables"
    slug = "aging-receivables"
    uses_dates = False

    def build(self):
        params = self.request.GET
        client = params.get("client", "")
        self.customer_type = _customer_type(params)
        self.client_id = int(client) if client.isdigit() else None
        return aging_report(
            customer_type=self.customer_type, client_id=self.client_id
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["customer_type"] = self.customer_type
        context["client_id"] = self.client_id
        context["clients"] = Client.objects.filter(
            pk__in=Invoice.objects.receivable().values("client_id")
        ).order_by("name")
        return context

    def sheets(self, report):
        labels = [label for _, label in report["buckets"]]
        detail = Sheet(
            title="Aging detail",
            headers=[
                "Client", "Customer type", "Invoice no.", "Issue date", "Due date",
                "Days past due", *labels, "Balance",
            ],
            rows=[
                [
                    row["client"].name,
                    row["client"].get_customer_type_display(),
                    row["invoice"].number,
                    row["invoice"].issue_date,
                    row["due_date"],
                    row["days"],
                    *[
                        row["balance"] if row["bucket"] == key else None
                        for key, _ in report["buckets"]
                    ],
                    row["balance"],
                ]
                for row in report["rows"]
            ],
            money=tuple(range(6, 6 + len(labels) + 1)),
            integers=(5,),
            dates=(3, 4),
            totals=[
                "Total", "", "", "", "", "",
                *report["totals_cells"], report["grand_total"],
            ],
        )
        by_client = Sheet(
            title="By client",
            headers=["Client", "Customer type", "Invoices", *labels, "Balance"],
            rows=[
                [
                    entry["client"].name,
                    entry["client"].get_customer_type_display(),
                    entry["count"],
                    *entry["cells"],
                    entry["total"],
                ]
                for entry in report["clients"]
            ],
            money=tuple(range(3, 3 + len(labels) + 1)),
            integers=(2,),
            totals=["Total", "", report["invoice_count"], *report["totals_cells"], report["grand_total"]],
        )
        return [detail, by_client]
