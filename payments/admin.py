from django.contrib import admin

from payments.models import Payment


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = (
        "payment_date",
        "invoice",
        "method",
        "amount",
        "transaction_id",
        "recorded_by",
    )
    list_filter = ("method", "payment_date")
    search_fields = ("invoice__number", "transaction_id", "paid_from")
    date_hierarchy = "payment_date"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
