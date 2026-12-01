from django.conf import settings
from django.core.cache import cache
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from core.validators import validate_hex_color

COMPANY_CACHE_KEY = "core:company-settings"

DEFAULT_WARRANTY_TERMS = (
    "1. Each product carries the brand or seller warranty stated against its line item, "
    "counted from the invoice date.\n"
    "2. Warranty does not cover physical damage, liquid damage, burn damage, incorrect "
    "voltage or adapter use, unauthorized opening or modification, or removed or "
    "tampered serial numbers and warranty seals.\n"
    "3. Consumables and cosmetic wear (mouse feet, keycaps, ear tips, cables worn by "
    "use) are excluded.\n"
    "4. \"7 Days Replacement\" applies only to manufacturing defects reported within 7 "
    "days of delivery, with original packaging and all accessories.\n"
    "5. The invoice number is required for every warranty or RMA claim.\n"
    "6. Return courier charges for RMA shipments are borne by the customer unless the "
    "fault is confirmed as a seller error."
)
DEFAULT_RMA_HOURS = (
    "11:30 AM - 7:00 PM, Saturday to Monday and Wednesday to Friday. Closed on Tuesday."
)


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class CompanySettings(models.Model):
    name = models.CharField(max_length=150, default="Detox Tech BD")
    legal_name = models.CharField(max_length=150, blank=True)
    tagline = models.CharField(
        max_length=200,
        blank=True,
        default="PC Peripherals, Custom Keyboards and Gaming Gear",
    )
    logo = models.ImageField(upload_to="company/", blank=True)
    accent_color = models.CharField(
        max_length=7, default="#059669", validators=[validate_hex_color]
    )

    address = models.TextField(default="Dhaka, Bangladesh")
    city = models.CharField(max_length=80, default="Dhaka")
    phone = models.CharField(max_length=30, blank=True)
    whatsapp = models.CharField(
        "WhatsApp support number", max_length=30, default="01340258608"
    )
    email = models.EmailField(blank=True)
    website = models.URLField(blank=True)

    bin_number = models.CharField("BIN", max_length=30, blank=True)
    tin_number = models.CharField("TIN", max_length=30, blank=True)
    default_vat_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=15,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    default_ait_rate = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )

    invoice_prefix = models.CharField(max_length=10, default="DTB")
    quote_prefix = models.CharField(max_length=10, default="QTN")
    default_due_days = models.PositiveSmallIntegerField(default=7)
    quote_validity_days = models.PositiveSmallIntegerField(default=7)

    courier_name = models.CharField(max_length=60, default="Pathao Courier")
    courier_inside_dhaka_standard = models.DecimalField(
        max_digits=8, decimal_places=2, default=60
    )
    courier_inside_dhaka_express = models.DecimalField(
        max_digits=8, decimal_places=2, default=80
    )
    courier_outside_dhaka_standard = models.DecimalField(
        max_digits=8, decimal_places=2, default=120
    )
    courier_outside_dhaka_express = models.DecimalField(
        max_digits=8, decimal_places=2, default=150
    )

    bkash_number = models.CharField("bKash number", max_length=30, blank=True)
    nagad_number = models.CharField("Nagad number", max_length=30, blank=True)
    rocket_number = models.CharField("Rocket number", max_length=30, blank=True)
    bank_name = models.CharField(max_length=120, blank=True)
    bank_account_name = models.CharField(max_length=120, blank=True)
    bank_account_number = models.CharField(max_length=40, blank=True)
    bank_branch = models.CharField(max_length=120, blank=True)
    bank_routing = models.CharField(max_length=20, blank=True)
    payment_instructions = models.TextField(blank=True)

    warranty_terms = models.TextField(default=DEFAULT_WARRANTY_TERMS)
    rma_hours = models.CharField(max_length=200, default=DEFAULT_RMA_HOURS)
    signatory_name = models.CharField(max_length=120, blank=True)
    signatory_title = models.CharField(
        max_length=120, default="Authorized Signature"
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Company settings"
        verbose_name_plural = "Company settings"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete(COMPANY_CACHE_KEY)

    def delete(self, *args, **kwargs):
        return (0, {})

    @classmethod
    def load(cls):
        instance = cache.get(COMPANY_CACHE_KEY)
        if instance is None:
            instance, _ = cls.objects.get_or_create(pk=1)
            cache.set(COMPANY_CACHE_KEY, instance, 300)
        return instance

    @property
    def display_legal_name(self):
        return self.legal_name or self.name

    @property
    def has_bank_details(self):
        return bool(self.bank_name and self.bank_account_number)


class AuditLog(models.Model):
    class Action(models.TextChoices):
        CREATE = "create", "Created"
        UPDATE = "update", "Updated"
        DELETE = "delete", "Deleted"
        LOGIN = "login", "Signed in"
        LOGOUT = "logout", "Signed out"
        STATUS = "status", "Status change"
        EXPORT = "export", "Export"
        EMAIL = "email", "Email sent"
        OTHER = "other", "Other"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="audit_entries",
    )
    username = models.CharField(max_length=150, blank=True)
    action = models.CharField(max_length=10, choices=Action.choices, db_index=True)
    model_label = models.CharField(max_length=100, blank=True)
    object_id = models.CharField(max_length=64, blank=True)
    object_repr = models.CharField(max_length=255, blank=True)
    message = models.CharField(max_length=255, blank=True)
    changes = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["model_label", "object_id"])]

    def __str__(self):
        target = self.object_repr or self.message
        return f"{self.get_action_display()}: {target}"
