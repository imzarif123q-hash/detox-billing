from django.contrib import admin

from invoices.models import Invoice, InvoiceItem


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0
    can_delete = False
    fields = (
        "position",
        "sku",
        "description",
        "quantity",
        "unit_price",
        "vat_rate",
        "line_total",
        "vat_amount",
        "serial_number",
    )
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = (
        "number",
        "doc_type",
        "client",
        "status",
        "issue_date",
        "due_date",
        "grand_total",
        "amount_paid",
    )
    list_filter = ("doc_type", "status", "is_cod", "vat_enabled")
    search_fields = ("number", "bill_name", "client__name", "courier_tracking_id")
    date_hierarchy = "issue_date"
    inlines = [InvoiceItemInline]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
