from django.contrib import admin, messages
from django.utils.translation import gettext_lazy as _

from . import services
from .models import BlacklistEntry, Complaint, RiskSignal


@admin.register(Complaint)
class ComplaintAdmin(admin.ModelAdmin):
    list_display = ("id", "reason", "author", "target_user", "task", "status", "created_at")
    list_filter = ("status", "reason")
    search_fields = ("author__phone", "target_user__phone", "text")
    raw_id_fields = ("author", "target_user", "task", "vacancy")
    readonly_fields = ("status", "resolved_by", "resolved_at", "created_at")
    actions = ["confirm", "reject"]

    @admin.action(description=_("Confirm selected complaints"))
    def confirm(self, request, queryset):
        count = 0
        for complaint in queryset.filter(status=Complaint.Status.NEW):
            services.resolve_complaint(complaint, request.user, confirmed=True)
            count += 1
        self.message_user(request, _("Confirmed: %(count)s") % {"count": count}, messages.SUCCESS)

    @admin.action(description=_("Reject selected complaints"))
    def reject(self, request, queryset):
        count = 0
        for complaint in queryset.filter(status=Complaint.Status.NEW):
            services.resolve_complaint(complaint, request.user, confirmed=False)
            count += 1
        self.message_user(request, _("Rejected: %(count)s") % {"count": count}, messages.WARNING)


@admin.register(RiskSignal)
class RiskSignalAdmin(admin.ModelAdmin):
    list_display = ("user", "kind", "score", "task", "is_reviewed", "created_at")
    list_filter = ("is_reviewed", "kind")
    search_fields = ("user__phone",)
    raw_id_fields = ("user", "task")
    actions = ["mark_reviewed"]

    @admin.action(description=_("Mark as reviewed"))
    def mark_reviewed(self, request, queryset):
        queryset.update(is_reviewed=True)


@admin.register(BlacklistEntry)
class BlacklistEntryAdmin(admin.ModelAdmin):
    list_display = ("phone", "device_fingerprint", "reason", "created_by", "created_at")
    search_fields = ("phone", "device_fingerprint")
    readonly_fields = ("created_by", "created_at")

    def save_model(self, request, obj, form, change):
        if not obj.created_by_id:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)
