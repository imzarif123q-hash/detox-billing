from datetime import date
from decimal import Decimal

from django import forms
from django.db.models import Sum
from django.utils import timezone

from core.forms import StyledFormMixin
from core.utils import format_bdt, quantize_money
from payments.models import Payment


class PaymentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Payment
        fields = (
            "amount",
            "method",
            "payment_date",
            "transaction_id",
            "paid_from",
            "note",
        )
        widgets = {
            "transaction_id": forms.TextInput(
                attrs={"class": "font-mono", "autocomplete": "off"}
            ),
            "paid_from": forms.TextInput(attrs={"placeholder": "01XXXXXXXXX"}),
        }

    def __init__(self, *args, invoice, **kwargs):
        super().__init__(*args, **kwargs)
        self.invoice = invoice
        self.instance.invoice = invoice

        others = Payment.objects.filter(invoice=invoice)
        if self.instance.pk:
            others = others.exclude(pk=self.instance.pk)
        paid_elsewhere = others.aggregate(total=Sum("amount"))["total"] or Decimal("0")
        self.max_amount = quantize_money(invoice.grand_total - paid_elsewhere)

        if not self.instance.pk:
            self.fields["amount"].initial = self.max_amount
            self.fields["payment_date"].initial = timezone.localdate
            self.fields["method"].initial = (
                Payment.Method.CASH_COD if invoice.is_cod else Payment.Method.BKASH
            )

    def clean_amount(self):
        amount = quantize_money(self.cleaned_data["amount"])
        if amount > self.max_amount:
            raise forms.ValidationError(
                f"Amount exceeds the balance due of {format_bdt(self.max_amount)}."
            )
        return amount

    def clean_payment_date(self):
        value = self.cleaned_data["payment_date"]
        if isinstance(value, date) and value > timezone.localdate():
            raise forms.ValidationError("Payment date cannot be in the future.")
        return value

    def clean_transaction_id(self):
        return "".join((self.cleaned_data.get("transaction_id") or "").split()).upper()

    def clean(self):
        cleaned = super().clean()
        method = cleaned.get("method")
        if (
            method in Payment.TRXID_METHODS
            and not cleaned.get("transaction_id")
            and "transaction_id" not in self.errors
        ):
            label = Payment.Method(method).label
            self.add_error(
                "transaction_id", f"A transaction ID is required for {label}."
            )
        return cleaned
