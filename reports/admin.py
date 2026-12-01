from django.contrib import admin

from reports.models import ReminderLog


@admin.register(ReminderLog)
class ReminderLogAdmin(admin.ModelAdmin):
    list_display = (
        "sent_at",
        "invoice",
        "threshold_days",
        "days_overdue",
        "balance_due",
        "to_email",
    )
    list_filter = ("threshold_days",)
    search_fields = ("invoice__number", "to_email")
    date_hierarchy = "sent_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
