from django.contrib import admin
from django.utils import timezone
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import Delivery

SECRET_FIELDS = ("pickup_code", "delivery_code", "tracking_token")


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
        "signal_alert_at",
        "stop_alert_at",
        "courier_on_map",
    )

    def get_fields(self, request, obj=None):
        fields = super().get_fields(request, obj)
        if request.user.is_superuser:
            return fields
        # With these codes anyone could take the cargo.
        return [field for field in fields if field not in SECRET_FIELDS]

    @admin.display(description=_("Last place of the courier"))
    def courier_on_map(self, obj):
        point = obj.locations.first()
        if point is None:
            return "-"
        url = f"https://www.openstreetmap.org/?mlat={point.latitude}&mlon={point.longitude}#map=17/{point.latitude}/{point.longitude}"
        return format_html(
            '<a href="{}" target="_blank" rel="noreferrer">{}</a>',
            url,
            f"{timezone.localtime(point.created_at):%d.%m.%Y %H:%M:%S}",
        )
