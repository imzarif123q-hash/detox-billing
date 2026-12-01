from decimal import Decimal

from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.utils.functional import cached_property
from django.views.generic import DetailView, FormView, ListView
from django_htmx.http import HttpResponseClientRedirect

from accounts.permissions import FinanceRequiredMixin
from core.mixins import HtmxPartialMixin, ListContextMixin, parse_date_param
from invoices.models import Invoice
from payments.forms import PaymentForm
from payments.models import Payment
from payments.services import (
    PaymentError,
    delete_payment,
    record_payment,
    update_payment,
)

ZERO = Decimal("0.00")


def go_to_invoice(request, invoice):
    url = invoice.get_absolute_url()
    if request.htmx:
        return HttpResponseClientRedirect(url)
    return redirect(url)


class PaymentListView(
    FinanceRequiredMixin, HtmxPartialMixin, ListContextMixin, ListView
):
    model = Payment
    template_name = "payments/payment_list.html"
    partial_template_name = "payments/_payment_rows.html"
    context_object_name = "payments"
    paginate_by = 30

    def get_queryset(self):
        params = self.request.GET
        queryset = Payment.objects.select_related(
            "invoice", "invoice__client", "recorded_by"
        )

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(invoice__number__icontains=search)
                | Q(invoice__bill_name__icontains=search)
                | Q(transaction_id__icontains=search)
                | Q(paid_from__icontains=search)
            )
        if params.get("method") in Payment.Method.values:
            queryset = queryset.filter(method=params["method"])
        client = params.get("client", "")
        if client.isdigit():
            queryset = queryset.filter(invoice__client_id=int(client))

        date_from = parse_date_param(params.get("from"))
        date_to = parse_date_param(params.get("to"))
        if date_from:
            queryset = queryset.filter(payment_date__gte=date_from)
        if date_to:
            queryset = queryset.filter(payment_date__lte=date_to)
        return queryset.order_by("-payment_date", "-id")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        aggregate = self.object_list.aggregate(count=Count("id"), total=Sum("amount"))
        labels = dict(Payment.Method.choices)
        breakdown = (
            self.object_list.order_by()
            .values("method")
            .annotate(n=Count("id"), total=Sum("amount"))
            .order_by("-total")
        )
        context["summary"] = {
            "count": aggregate["count"],
            "total": aggregate["total"] or ZERO,
        }
        context["by_method"] = [
            {
                "method": row["method"],
                "label": labels.get(row["method"], row["method"]),
                "count": row["n"],
                "total": row["total"] or ZERO,
            }
            for row in breakdown
        ]
        context["methods"] = Payment.Method.choices
        return context


class PaymentCreateView(FinanceRequiredMixin, HtmxPartialMixin, FormView):
    form_class = PaymentForm
    template_name = "payments/payment_form.html"
    partial_template_name = "payments/_payment_form.html"

    @cached_property
    def invoice(self):
        return get_object_or_404(
            Invoice.objects.select_related("client").invoices(),
            pk=self.kwargs["invoice_pk"],
        )

    def guard(self):
        if self.invoice.can_receive_payment:
            return None
        messages.error(
            self.request,
            f"{self.invoice.number} cannot receive payments while it is "
            f"{self.invoice.get_status_display().lower()}.",
        )
        return go_to_invoice(self.request, self.invoice)

    def get(self, request, *args, **kwargs):
        return self.guard() or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        return self.guard() or super().post(request, *args, **kwargs)

    def get_initial(self):
        return {
            "amount": self.invoice.balance_due,
            "method": (
                Payment.Method.CASH_COD if self.invoice.is_cod else Payment.Method.BKASH
            ),
        }

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["invoice"] = self.invoice
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invoice"] = self.invoice
        context["page_title"] = f"Record payment for {self.invoice.number}"
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            payment = record_payment(
                self.invoice,
                amount=data["amount"],
                method=data["method"],
                payment_date=data["payment_date"],
                transaction_id=data["transaction_id"],
                paid_from=data["paid_from"],
                note=data["note"],
                user=self.request.user,
            )
        except PaymentError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(
            self.request,
            f"Payment of {payment.amount} recorded. {self.invoice.number} is now "
            f"{self.invoice.get_status_display().lower()}.",
        )
        return go_to_invoice(self.request, self.invoice)


class PaymentUpdateView(FinanceRequiredMixin, HtmxPartialMixin, FormView):
    form_class = PaymentForm
    template_name = "payments/payment_form.html"
    partial_template_name = "payments/_payment_form.html"

    @cached_property
    def payment(self):
        return get_object_or_404(
            Payment.objects.select_related("invoice", "invoice__client"),
            pk=self.kwargs["pk"],
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["invoice"] = self.payment.invoice
        kwargs["instance"] = self.payment
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["invoice"] = self.payment.invoice
        context["payment"] = self.payment
        context["page_title"] = f"Edit payment on {self.payment.invoice.number}"
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        invoice = self.payment.invoice
        try:
            update_payment(
                self.payment,
                amount=data["amount"],
                method=data["method"],
                payment_date=data["payment_date"],
                transaction_id=data["transaction_id"],
                paid_from=data["paid_from"],
                note=data["note"],
                user=self.request.user,
            )
        except PaymentError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, f"Payment on {invoice.number} updated.")
        return go_to_invoice(self.request, invoice)


class PaymentDeleteView(FinanceRequiredMixin, DetailView):
    model = Payment
    template_name = "payments/payment_confirm_delete.html"
    context_object_name = "payment"

    def get_queryset(self):
        return Payment.objects.select_related("invoice", "invoice__client")

    def post(self, request, *args, **kwargs):
        payment = self.get_object()
        invoice = delete_payment(payment, user=request.user)
        messages.success(
            request,
            f"Payment deleted. {invoice.number} is now {invoice.get_status_display().lower()}.",
        )
        return redirect(invoice)
