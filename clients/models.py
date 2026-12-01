from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from clients.constants import DISTRICT_CHOICES
from clients.validators import digits_only, validate_bin, validate_tin
from core.models import TimeStampedModel
from core.validators import normalize_bd_phone, validate_bd_phone


class Client(TimeStampedModel):
    class CustomerType(models.TextChoices):
        RETAIL = "retail", "Retail / Gamer"
        CORPORATE = "corporate", "Corporate / B2B"

    class Zone(models.TextChoices):
        INSIDE = "inside_dhaka", "Inside Dhaka"
        OUTSIDE = "outside_dhaka", "Outside Dhaka"

    code = models.CharField(
        max_length=12, unique=True, null=True, blank=True, editable=False
    )
    customer_type = models.CharField(
        max_length=12,
        choices=CustomerType.choices,
        default=CustomerType.RETAIL,
        db_index=True,
    )
    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, validators=[validate_bd_phone])
    alt_phone = models.CharField(
        "Alternative phone", max_length=20, blank=True, validators=[validate_bd_phone]
    )
    email = models.EmailField(blank=True)

    address = models.TextField("Delivery address")
    area = models.CharField("Area / Thana", max_length=80, blank=True)
    district = models.CharField(
        max_length=40, choices=DISTRICT_CHOICES, default="Dhaka", db_index=True
    )
    delivery_zone = models.CharField(
        max_length=14, choices=Zone.choices, default=Zone.INSIDE
    )

    bin_number = models.CharField(
        "BIN", max_length=20, blank=True, validators=[validate_bin]
    )
    tin_number = models.CharField(
        "TIN", max_length=20, blank=True, validators=[validate_tin]
    )

    default_due_days = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text="Leave blank to use the company default payment terms.",
    )
    credit_limit = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
        help_text="Leave blank for no credit limit.",
    )
    opening_balance = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        help_text="Amount owed before this system was used. Negative for an advance.",
    )
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["name"]
        indexes = [
            models.Index(fields=["name"]),
            models.Index(fields=["phone"]),
        ]

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.district != "Dhaka" and self.delivery_zone == self.Zone.INSIDE:
            raise ValidationError(
                {"delivery_zone": "Only Dhaka district addresses can be Inside Dhaka."}
            )

    def save(self, *args, **kwargs):
        self.name = (self.name or "").strip()
        self.phone = normalize_bd_phone(self.phone)
        if self.alt_phone:
            self.alt_phone = normalize_bd_phone(self.alt_phone)
        self.bin_number = digits_only(self.bin_number)
        self.tin_number = digits_only(self.tin_number)
        super().save(*args, **kwargs)
        if not self.code:
            code = f"CL-{self.pk:05d}"
            type(self).objects.filter(pk=self.pk).update(code=code)
            self.code = code

    @property
    def is_corporate(self):
        return self.customer_type == self.CustomerType.CORPORATE

    @property
    def vat_challan_ready(self):
        return bool(self.bin_number)

    @property
    def location_label(self):
        return ", ".join(part for part in (self.area, self.district) if part)

    def effective_due_days(self, company_default):
        if self.default_due_days is not None:
            return self.default_due_days
        return company_default
