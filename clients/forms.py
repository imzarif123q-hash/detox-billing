from django import forms
from django.core.exceptions import ValidationError

from clients.models import Client
from core.forms import StyledFormMixin
from core.validators import normalize_bd_phone


class ClientForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Client
        fields = (
            "customer_type",
            "name",
            "contact_person",
            "phone",
            "alt_phone",
            "email",
            "address",
            "area",
            "district",
            "delivery_zone",
            "bin_number",
            "tin_number",
            "default_due_days",
            "credit_limit",
            "opening_balance",
            "notes",
            "is_active",
        )
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "notes": forms.Textarea(attrs={"rows": 3}),
            "phone": forms.TextInput(
                attrs={"placeholder": "+8801XXXXXXXXX", "inputmode": "tel"}
            ),
            "alt_phone": forms.TextInput(
                attrs={"placeholder": "+8801XXXXXXXXX", "inputmode": "tel"}
            ),
            "area": forms.TextInput(attrs={"list": "area-suggestions"}),
            "bin_number": forms.TextInput(
                attrs={"placeholder": "13 digits", "inputmode": "numeric"}
            ),
            "tin_number": forms.TextInput(
                attrs={"placeholder": "12 digits", "inputmode": "numeric"}
            ),
        }
        labels = {
            "default_due_days": "Payment terms (days)",
            "credit_limit": "Credit limit (BDT)",
            "opening_balance": "Opening balance (BDT)",
        }

    def clean_phone(self):
        phone = normalize_bd_phone(self.cleaned_data["phone"])
        duplicate = (
            Client.objects.filter(phone=phone).exclude(pk=self.instance.pk).first()
        )
        if duplicate:
            raise ValidationError(
                f"A client with this phone number already exists: {duplicate.name}."
            )
        return phone

    def clean_alt_phone(self):
        value = self.cleaned_data.get("alt_phone", "")
        return normalize_bd_phone(value) if value else ""
