from django.contrib import admin

from .models import ServiceTransaction, WebhookEvent


@admin.register(ServiceTransaction)
class ServiceTransactionAdmin(admin.ModelAdmin):
    list_display = ("internal_reference", "service_type", "provider", "status",
                    "amount", "currency", "user", "created_at")
    list_filter = ("service_type", "status", "provider", "currency")
    search_fields = ("internal_reference", "provider_reference", "user__email")
    readonly_fields = [f.name for f in ServiceTransaction._meta.fields]


@admin.register(WebhookEvent)
class WebhookEventAdmin(admin.ModelAdmin):
    list_display = ("provider", "event_type", "status", "signature_valid", "created_at")
    list_filter = ("provider", "status", "signature_valid")
    search_fields = ("external_id",)
    readonly_fields = [f.name for f in WebhookEvent._meta.fields]


from .models import VirtualAccount  # noqa: E402


@admin.register(VirtualAccount)
class VirtualAccountAdmin(admin.ModelAdmin):
    list_display = ("account_number", "bank_name", "account_name", "user", "is_active", "created_at")
    search_fields = ("account_number", "account_name", "user__email", "tx_ref")
    list_filter = ("bank_name", "is_active")
    readonly_fields = ("user", "provider", "account_number", "bank_name", "account_name", "tx_ref",
                       "provider_reference", "created_at", "updated_at")
