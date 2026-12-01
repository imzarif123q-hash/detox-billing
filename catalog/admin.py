from django.contrib import admin

from catalog.models import Product, StockMovement


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "sku",
        "name",
        "brand",
        "category",
        "unit_price",
        "stock_quantity",
        "is_active",
    )
    list_filter = ("category", "brand", "is_active", "track_stock")
    search_fields = ("sku", "name", "brand")
    readonly_fields = ("stock_quantity", "created_at", "updated_at")


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "created_at",
        "product",
        "quantity_change",
        "balance_after",
        "reason",
        "reference",
        "created_by",
    )
    list_filter = ("reason",)
    search_fields = ("product__name", "product__sku", "reference")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
