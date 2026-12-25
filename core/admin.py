from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from .models import AuditLog, PlatformSettings, ProblemReport


@admin.register(PlatformSettings)
class PlatformSettingsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        obj = PlatformSettings.load()
        return redirect("admin:core_platformsettings_change", obj.pk)


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor", "action", "object_type", "object_id")
    list_filter = ("action", "object_type")
    search_fields = ("actor__phone", "object_id")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(ProblemReport)
class ProblemReportAdmin(admin.ModelAdmin):
    list_display = ("id", "text", "page", "user", "is_fixed", "created_at")
    list_editable = ("is_fixed",)
    list_filter = ("is_fixed",)
    search_fields = ("text", "page", "user__phone")
    fields = ("text", "picture", "page", "browser", "user", "is_fixed", "created_at")
    readonly_fields = ("text", "picture", "page", "browser", "user", "created_at")

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        urls = [
            path(
                "<int:pk>/screenshot/",
                self.admin_site.admin_view(self.screenshot_view),
                name="core_problemreport_screenshot",
            ),
        ]
        return urls + super().get_urls()

    @admin.display(description=_("Screenshot"))
    def picture(self, obj):
        if not obj.screenshot:
            return "-"
        url = reverse("admin:core_problemreport_screenshot", args=[obj.pk])
        return format_html('<a href="{0}" target="_blank"><img src="{0}" style="max-height:400px"></a>', url)

    def screenshot_view(self, request, pk):
        report = get_object_or_404(ProblemReport, pk=pk)
        if not self.has_view_permission(request, report):
            raise PermissionDenied
        if not report.screenshot:
            raise Http404
        return FileResponse(report.screenshot.open("rb"))
