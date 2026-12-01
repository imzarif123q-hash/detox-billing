from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from core.models import TimeStampedModel


class Payment(TimeStampedModel):
    class Method(models.TextChoices):
        CASH_COD = "cash_cod", "Cash / Pathao COD"
        BKASH = "bkash", "bKash"
        NAGAD = "nagad", "Nagad"
        ROCKET = "rocket", "Rocket"
        BANK = "bank", "Bank Transfer"
        CARD = "card", "Card"

    TRXID_METHODS = (
        Method.BKASH,
        Method.NAGAD,
        Method.ROCKET,
        Method.BANK,
        Method.CARD,
    )

    invoice = models.ForeignKey(
        "invoices.Invoice", on_delete=models.PROTECT, related_name="payments"
    )
    amount = models.DecimalField(
        "Amount (BDT)",
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    method = models.CharField(
        max_length=10, choices=Method.choices, default=Method.BKASH, db_index=True
    )
    payment_date = models.DateField(default=timezone.localdate, db_index=True)
    transaction_id = models.CharField(
        "TrxID / reference",
        max_length=60,
        blank=True,
        help_text="bKash, Nagad or Rocket TrxID, bank reference, or card approval code.",
    )
    paid_from = models.CharField(
        "Paid from", max_length=40, blank=True,
        help_text="Sender wallet number or account.",
    )
    note = models.CharField(max_length=255, blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        ordering = ["-payment_date", "-id"]
        indexes = [models.Index(fields=["invoice", "payment_date"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0), name="payment_amount_positive"
            ),
            models.UniqueConstraint(
                fields=["method", "transaction_id"],
                condition=~Q(transaction_id=""),
                name="unique_trxid_per_method",
                violation_error_message=(
                    "A payment with this method and transaction ID is already recorded."
                ),
            ),
        ]

    def __str__(self):
        return f"{self.invoice.number} {self.get_method_display()} {self.amount}"

    def save(self, *args, **kwargs):
        self.transaction_id = "".join((self.transaction_id or "").split()).upper()
        self.paid_from = (self.paid_from or "").strip()
        super().save(*args, **kwargs)
