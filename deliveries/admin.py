from django.contrib import admin
from django.utils.translation import gettext_lazy as _

from .models import Delivery


class FlaggedFilter(admin.SimpleListFilter):
    title = _("moderator signal")
    parameter_name = "flagged"

    def lookups(self, request, model_admin):
        return [("yes", _("Yes")), ("no", _("No"))]

    def queryset(self, request, queryset):
        if self.value() == "yes":
            return queryset.filter(flagged_at__isnull=False)
        if self.value() == "no":
            return queryset.filter(flagged_at__isnull=True)
        return queryset


@admin.register(Delivery)
class DeliveryAdmin(admin.ModelAdmin):
    list_display = (
        "task",
        "from_address",
        "to_address",
        "declared_value",
        "deadline",
        "delivered_at",
        "flagged_at",
    )
    list_filter = (FlaggedFilter,)
    search_fields = ("recipient_phone", "task__customer__phone", "task__executor__phone")
    raw_id_fields = ("task",)
    readonly_fields = (
        "pickup_code",
        "delivery_code",
        "tracking_token",
        "picked_up_at",
        "delivered_at",
        "wrong_code_attempts",
        "flagged_at",
        "deadline_alert_sent_at",
    )
