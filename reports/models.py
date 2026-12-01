from django.db import models
from django.utils import timezone


class ReminderLog(models.Model):
    invoice = models.ForeignKey(
        "invoices.Invoice", on_delete=models.CASCADE, related_name="reminders"
    )
    threshold_days = models.PositiveSmallIntegerField()
    days_overdue = models.PositiveIntegerField()
    balance_due = models.DecimalField(max_digits=14, decimal_places=2)
    to_email = models.EmailField()
    sent_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-sent_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "threshold_days"],
                name="unique_reminder_per_invoice_stage",
            ),
        ]

    def __str__(self):
        return f"{self.invoice.number}: reminder after {self.threshold_days} days"
