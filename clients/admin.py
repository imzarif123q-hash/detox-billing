from django.contrib import admin

from clients.models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = (
        "code",
        "name",
        "customer_type",
        "phone",
        "district",
        "delivery_zone",
        "is_active",
    )
    list_filter = ("customer_type", "delivery_zone", "district", "is_active")
    search_fields = ("name", "contact_person", "phone", "email", "code", "bin_number")
    readonly_fields = ("code", "created_at", "updated_at")
    autocomplete_fields = ()
