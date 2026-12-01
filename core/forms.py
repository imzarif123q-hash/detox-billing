from django import forms

from core.models import CompanySettings


class StyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(
                    attrs={"type": "date"}, format="%Y-%m-%d"
                )
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                base = "checkbox"
            elif isinstance(widget, forms.FileInput):
                base = "file-input"
            elif getattr(widget, "input_type", "") == "color":
                base = "color-input"
            elif isinstance(widget, forms.Select):
                base = "input select"
            elif isinstance(widget, (forms.RadioSelect, forms.CheckboxSelectMultiple)):
                base = ""
            else:
                base = "input"
            if isinstance(widget, forms.Textarea):
                widget.attrs.setdefault("rows", 3)
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {base}".strip()


class CompanySettingsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CompanySettings
        fields = "__all__"
        widgets = {
            "accent_color": forms.TextInput(attrs={"type": "color"}),
            "address": forms.Textarea(attrs={"rows": 3}),
            "payment_instructions": forms.Textarea(attrs={"rows": 4}),
            "warranty_terms": forms.Textarea(attrs={"rows": 10}),
        }
