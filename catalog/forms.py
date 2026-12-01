from django import forms

from catalog.models import Product, StockMovement
from core.forms import StyledFormMixin


class ProductForm(StyledFormMixin, forms.ModelForm):
    opening_stock = forms.IntegerField(
        min_value=0,
        required=False,
        initial=0,
        help_text="Units on hand today. Recorded as an opening stock movement.",
    )

    field_order = (
        "sku",
        "name",
        "brand",
        "category",
        "description",
        "unit",
        "unit_price",
        "cost_price",
        "default_vat_rate",
        "hs_code",
        "warranty_period",
        "track_stock",
        "opening_stock",
        "low_stock_threshold",
        "allow_backorder",
        "image",
        "is_active",
    )

    class Meta:
        model = Product
        fields = (
            "sku",
            "name",
            "brand",
            "category",
            "description",
            "unit",
            "unit_price",
            "cost_price",
            "default_vat_rate",
            "hs_code",
            "warranty_period",
            "track_stock",
            "low_stock_threshold",
            "allow_backorder",
            "image",
            "is_active",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "brand": forms.TextInput(attrs={"list": "brand-suggestions"}),
            "warranty_period": forms.TextInput(attrs={"list": "warranty-presets"}),
            "sku": forms.TextInput(attrs={"placeholder": "Auto-generated if blank"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            del self.fields["opening_stock"]

    def clean_sku(self):
        return (self.cleaned_data.get("sku") or "").strip().upper()


class StockAdjustmentForm(StyledFormMixin, forms.Form):
    ADJUSTMENT_REASONS = [
        (StockMovement.Reason.PURCHASE.value, StockMovement.Reason.PURCHASE.label),
        (StockMovement.Reason.RETURN.value, StockMovement.Reason.RETURN.label),
        (StockMovement.Reason.RMA.value, StockMovement.Reason.RMA.label),
        (StockMovement.Reason.DAMAGE.value, StockMovement.Reason.DAMAGE.label),
        (StockMovement.Reason.ADJUSTMENT.value, StockMovement.Reason.ADJUSTMENT.label),
    ]

    quantity_change = forms.IntegerField(
        label="Quantity change",
        help_text="Positive to add stock, negative to remove stock.",
    )
    reason = forms.ChoiceField(choices=ADJUSTMENT_REASONS)
    note = forms.CharField(max_length=255, required=False)

    def clean_quantity_change(self):
        value = self.cleaned_data["quantity_change"]
        if value == 0:
            raise forms.ValidationError("Quantity change cannot be zero.")
        return value
