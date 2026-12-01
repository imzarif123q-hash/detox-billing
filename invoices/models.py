import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.urls import reverse
from django.utils import timezone

from clients.models import Client
from core.models import TimeStampedModel
from core.utils import taka_to_words

ZERO = Decimal("0.00")


def money_field(**kwargs):
    return models.DecimalField(max_digits=14, decimal_places=2, **kwargs)


class InvoiceQuerySet(models.QuerySet):
    def invoices(self):
        return self.filter(doc_type=Invoice.DocType.INVOICE)

    def quotations(self):
        return self.filter(doc_type=Invoice.DocType.QUOTATION)

    def billable(self):
        return self.invoices().exclude(
            status__in=[Invoice.Status.DRAFT, Invoice.Status.CANCELLED]
        )

    def receivable(self):
        return self.invoices().filter(
            status__in=[
                Invoice.Status.SENT,
                Invoice.Status.PARTIALLY_PAID,
                Invoice.Status.OVERDUE,
            ]
        )

    def with_balance(self):
        return self.annotate(balance=F("grand_total") - F("amount_paid"))

    def search(self, term):
        term = (term or "").strip()
        if not term:
            return self
        return self.filter(
            Q(number__icontains=term)
            | Q(bill_name__icontains=term)
            | Q(client__name__icontains=term)
            | Q(client__phone__icontains=term)
            | Q(courier_tracking_id__icontains=term)
        )


class Invoice(TimeStampedModel):
    class DocType(models.TextChoices):
        INVOICE = "invoice", "Invoice"
        QUOTATION = "quotation", "Quotation"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SENT = "sent", "Sent"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        CANCELLED = "cancelled", "Cancelled"

    class DiscountType(models.TextChoices):
        AMOUNT = "amount", "Amount (BDT)"
        PERCENT = "percent", "Percent"

    class CourierService(models.TextChoices):
        STANDARD = "standard", "Standard"
        EXPRESS = "express", "Express"

    class PrintLanguage(models.TextChoices):
        ENGLISH = "en", "English"
        BANGLA = "bn", "Bangla"
        BILINGUAL = "both", "English and Bangla"

    doc_type = models.CharField(
        max_length=10,
        choices=DocType.choices,
        default=DocType.INVOICE,
        db_index=True,
    )
    number = models.CharField(max_length=24, unique=True, blank=True, editable=False)
    client = models.ForeignKey(
        Client, on_delete=models.PROTECT, related_name="invoices"
    )
    status = models.CharField(
        max_length=14, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    source_quotation = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        editable=False,
        on_delete=models.SET_NULL,
        related_name="converted_invoice",
    )

    issue_date = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    valid_until = models.DateField("Valid until", null=True, blank=True)

    bill_name = models.CharField(max_length=150, blank=True)
    bill_contact = models.CharField(max_length=120, blank=True)
    bill_phone = models.CharField(max_length=20, blank=True)
    bill_email = models.EmailField(blank=True)
    bill_address = models.TextField(blank=True)
    bill_bin = models.CharField("Client BIN", max_length=20, blank=True)
    bill_tin = models.CharField("Client TIN", max_length=20, blank=True)

    vat_enabled = models.BooleanField("Charge VAT", default=True)
    ait_rate = models.DecimalField(
        "AIT %",
        max_digits=5,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    discount_type = models.CharField(
        max_length=8, choices=DiscountType.choices, default=DiscountType.AMOUNT
    )
    discount_value = money_field(default=0, validators=[MinValueValidator(0)])

    courier_name = models.CharField(max_length=60, blank=True)
    courier_zone = models.CharField(
        max_length=14, choices=Client.Zone.choices, default=Client.Zone.INSIDE
    )
    courier_service = models.CharField(
        max_length=10,
        choices=CourierService.choices,
        default=CourierService.STANDARD,
    )
    courier_charge = money_field(default=0, validators=[MinValueValidator(0)])
    courier_tracking_id = models.CharField(
        "Courier consignment ID", max_length=60, blank=True
    )
    is_cod = models.BooleanField("Cash on delivery", default=False)

    subtotal = money_field(default=0)
    discount_amount = money_field(default=0)
    taxable_amount = money_field(default=0)
    vat_amount = money_field(default=0)
    gross_total = money_field(default=0)
    ait_amount = money_field(default=0)
    grand_total = money_field(default=0)
    amount_paid = money_field(default=0)

    notes = models.TextField(blank=True)
    internal_notes = models.TextField(blank=True)
    terms = models.TextField(blank=True)
    print_language = models.CharField(
        max_length=4,
        choices=PrintLanguage.choices,
        default=PrintLanguage.ENGLISH,
    )

    stock_deducted = models.BooleanField(default=False, editable=False)
    sent_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancelled_at = models.DateTimeField(null=True, blank=True, editable=False)
    cancel_reason = models.CharField(max_length=255, blank=True, editable=False)
    converted_at = models.DateTimeField(null=True, blank=True, editable=False)
    public_token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    objects = InvoiceQuerySet.as_manager()

    class Meta:
        ordering = ["-issue_date", "-id"]
        indexes = [
            models.Index(fields=["doc_type", "status"]),
            models.Index(fields=["client", "issue_date"]),
            models.Index(fields=["due_date"]),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(grand_total__gte=0),
                name="invoice_grand_total_non_negative",
            ),
        ]

    def __str__(self):
        return self.number or "Unnumbered draft"

    def get_absolute_url(self):
        return reverse("invoices:detail", kwargs={"pk": self.pk})

    @property
    def is_invoice(self):
        return self.doc_type == self.DocType.INVOICE

    @property
    def is_quotation(self):
        return self.doc_type == self.DocType.QUOTATION

    @property
    def doc_label(self):
        return self.get_doc_type_display()

    @property
    def balance_due(self):
        return self.grand_total - self.amount_paid

    @property
    def is_editable(self):
        if self.converted_at is not None or self.status == self.Status.CANCELLED:
            return False
        if self.is_quotation:
            return self.status in (self.Status.DRAFT, self.Status.SENT)
        return self.status == self.Status.DRAFT

    @property
    def is_deletable(self):
        return self.status == self.Status.DRAFT and self.converted_at is None

    @property
    def can_issue(self):
        return self.is_invoice and self.status == self.Status.DRAFT

    @property
    def can_receive_payment(self):
        return self.is_invoice and self.status in (
            self.Status.SENT,
            self.Status.PARTIALLY_PAID,
            self.Status.OVERDUE,
        )

    @property
    def can_cancel(self):
        return (
            self.status != self.Status.CANCELLED
            and self.amount_paid == 0
            and self.converted_at is None
        )

    @property
    def can_convert(self):
        return (
            self.is_quotation
            and self.status != self.Status.CANCELLED
            and self.converted_at is None
        )

    @property
    def is_expired(self):
        return bool(
            self.is_quotation
            and self.valid_until
            and self.converted_at is None
            and self.status != self.Status.CANCELLED
            and self.valid_until < timezone.localdate()
        )

    @property
    def days_overdue(self):
        if not self.is_invoice or not self.due_date or self.balance_due <= 0:
            return 0
        if self.status not in (
            self.Status.SENT,
            self.Status.PARTIALLY_PAID,
            self.Status.OVERDUE,
        ):
            return 0
        return max((timezone.localdate() - self.due_date).days, 0)

    @property
    def display_status(self):
        if self.is_quotation:
            if self.converted_at is not None:
                return "Converted"
            if self.is_expired:
                return "Expired"
        return self.get_status_display()

    @property
    def amount_in_words(self):
        return taka_to_words(self.grand_total, "en")

    @property
    def amount_in_words_bn(self):
        return taka_to_words(self.grand_total, "bn")


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(
        Invoice, on_delete=models.CASCADE, related_name="items"
    )
    position = models.PositiveSmallIntegerField(default=0)
    product = models.ForeignKey(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoice_items",
    )
    sku = models.CharField("SKU", max_length=40, blank=True)
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=20, default="pcs")
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(
        max_digits=12, decimal_places=2, validators=[MinValueValidator(0)]
    )
    vat_rate = models.DecimalField(
        "VAT %",
        max_digits=5,
        decimal_places=2,
        default=15,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    warranty = models.CharField(max_length=80, blank=True)
    serial_number = models.CharField(
        max_length=255,
        blank=True,
        help_text="For several units, separate serial numbers with commas.",
    )
    warranty_note = models.CharField(max_length=200, blank=True)

    line_total = money_field(default=0)
    taxable_value = money_field(default=0)
    vat_amount = money_field(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gte=1), name="invoice_item_quantity_positive"
            ),
        ]

    def __str__(self):
        return f"{self.description} x {self.quantity}"

    @property
    def discount_amount(self):
        return self.line_total - self.taxable_value

    @property
    def total_with_vat(self):
        return self.taxable_value + self.vat_amount


class DocumentSequence(models.Model):
    doc_type = models.CharField(max_length=10, choices=Invoice.DocType.choices)
    year = models.PositiveSmallIntegerField()
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["doc_type", "year"], name="unique_sequence_per_type_year"
            ),
        ]

    def __str__(self):
        return f"{self.doc_type} {self.year}: {self.last_number}"
