from decimal import Decimal

from django import forms
from django.db.models import Q
from django.forms import BaseFormSet, formset_factory
from django.utils import timezone

from catalog.models import Product
from clients.models import Client
from core.forms import StyledFormMixin
from core.models import CompanySettings
from invoices.models import Invoice

NUMERIC_DEFAULTS = ("discount_value", "courier_charge", "ait_rate")


class DocumentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Invoice
        fields = (
            "client",
            "issue_date",
            "due_date",
            "valid_until",
            "vat_enabled",
            "ait_rate",
            "discount_type",
            "discount_value",
            "courier_name",
            "courier_zone",
            "courier_service",
            "courier_charge",
            "courier_tracking_id",
            "is_cod",
            "print_language",
            "notes",
            "internal_notes",
            "terms",
        )
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
            "internal_notes": forms.Textarea(attrs={"rows": 3}),
            "terms": forms.Textarea(attrs={"rows": 8}),
        }

    def __init__(self, *args, doc_type=Invoice.DocType.INVOICE, **kwargs):
        super().__init__(*args, **kwargs)
        company = CompanySettings.load()

        if self.instance.pk:
            self.doc_type = self.instance.doc_type
        else:
            self.doc_type = doc_type
            self.instance.doc_type = doc_type
            self.fields["issue_date"].initial = timezone.localdate
            self.fields["ait_rate"].initial = company.default_ait_rate
            self.fields["courier_name"].initial = company.courier_name
            self.fields["terms"].initial = company.warranty_terms

        clients = Client.objects.filter(is_active=True)
        if self.instance.pk and self.instance.client_id:
            clients = Client.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.client_id)
            )
        self.fields["client"].queryset = clients.order_by("name")

        for name in NUMERIC_DEFAULTS:
            self.fields[name].required = False

        if self.doc_type == Invoice.DocType.QUOTATION:
            for name in ("due_date", "is_cod", "courier_tracking_id"):
                del self.fields[name]
        else:
            del self.fields["valid_until"]

    def clean(self):
        cleaned = super().clean()
        for name in NUMERIC_DEFAULTS:
            if cleaned.get(name) is None and name not in self.errors:
                cleaned[name] = Decimal("0")

        issue = cleaned.get("issue_date")
        due = cleaned.get("due_date")
        valid = cleaned.get("valid_until")
        if issue and due and due < issue:
            self.add_error("due_date", "Due date cannot be before the issue date.")
        if issue and valid and valid < issue:
            self.add_error("valid_until", "Validity cannot end before the issue date.")
        if (
            cleaned.get("discount_type") == Invoice.DiscountType.PERCENT
            and (cleaned.get("discount_value") or 0) > 100
        ):
            self.add_error("discount_value", "A percent discount cannot exceed 100.")
        return cleaned


class DocumentItemForm(StyledFormMixin, forms.Form):
    product = forms.ModelChoiceField(
        queryset=Product.objects.all(), required=False, widget=forms.HiddenInput
    )
    description = forms.CharField(max_length=255, required=False)
    sku = forms.CharField(max_length=40, required=False, label="SKU")
    unit = forms.CharField(max_length=20, required=False, initial="pcs")
    quantity = forms.IntegerField(min_value=1, initial=1)
    unit_price = forms.DecimalField(
        min_value=0, max_digits=12, decimal_places=2, label="Unit price"
    )
    vat_rate = forms.DecimalField(
        min_value=0, max_value=100, max_digits=5, decimal_places=2, initial=15, label="VAT %"
    )
    warranty = forms.CharField(max_length=80, required=False)
    serial_number = forms.CharField(max_length=255, required=False, label="Serial number")
    warranty_note = forms.CharField(max_length=200, required=False, label="Warranty note")

    def clean(self):
        cleaned = super().clean()
        if not cleaned.get("description") and not cleaned.get("product"):
            self.add_error("description", "Choose a product or type a description.")
        return cleaned


class BaseDocumentItemFormSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not self.get_items_data():
            raise forms.ValidationError("Add at least one line item.")

    def get_items_data(self):
        items = []
        for form in self.forms:
            data = getattr(form, "cleaned_data", None)
            if not data or self._should_delete_form(form):
                continue
            product = data.get("product")
            items.append(
                {
                    "product": product,
                    "description": data.get("description")
                    or (product.name if product else ""),
                    "sku": data.get("sku") or (product.sku if product else ""),
                    "unit": data.get("unit") or "pcs",
                    "quantity": data["quantity"],
                    "unit_price": data["unit_price"],
                    "vat_rate": data["vat_rate"],
                    "warranty": data.get("warranty", ""),
                    "serial_number": data.get("serial_number", ""),
                    "warranty_note": data.get("warranty_note", ""),
                }
            )
        return items


DocumentItemFormSet = formset_factory(
    DocumentItemForm,
    formset=BaseDocumentItemFormSet,
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


def items_initial(document):
    return [
        {
            "product": item.product_id,
            "description": item.description,
            "sku": item.sku,
            "unit": item.unit,
            "quantity": item.quantity,
            "unit_price": item.unit_price,
            "vat_rate": item.vat_rate,
            "warranty": item.warranty,
            "serial_number": item.serial_number,
            "warranty_note": item.warranty_note,
        }
        for item in document.items.all()
    ]


class CancelDocumentForm(StyledFormMixin, forms.Form):
    reason = forms.CharField(
        max_length=255, widget=forms.Textarea(attrs={"rows": 3})
    )


class TrackingForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ("courier_name", "courier_tracking_id")

    def clean_courier_tracking_id(self):
        return (self.cleaned_data.get("courier_tracking_id") or "").strip()


class EmailDocumentForm(StyledFormMixin, forms.Form):
    to_email = forms.EmailField(label="To")
    subject = forms.CharField(max_length=200)
    message = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 6}))
    attach_pdf = forms.BooleanField(required=False, initial=True, label="Attach PDF")
