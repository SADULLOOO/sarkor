from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse

from .models import Response, Review, Task, TaskPhoto, TaskStatistics
from .statistics import PERIODS, collect_statistics


class TaskPhotoInline(admin.TabularInline):
    model = TaskPhoto
    extra = 0


class ResponseInline(admin.TabularInline):
    model = Response
    extra = 0
    raw_id_fields = ("executor",)


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("id", "__str__", "type", "category", "district", "budget", "status", "created_at")
    list_filter = ("status", "type", "category", "district")
    search_fields = ("description", "customer__phone", "executor__phone")
    raw_id_fields = ("customer", "executor")
    date_hierarchy = "created_at"
    inlines = [TaskPhotoInline, ResponseInline]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ("task", "author", "target", "rating", "created_at")
    list_filter = ("rating",)
    raw_id_fields = ("task", "author", "target")


@admin.register(TaskStatistics)
class TaskStatisticsAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied

        days = request.GET.get("days", "")
        days = int(days) if days in ("7", "30", "90") else 30
        context = {
            **self.admin_site.each_context(request),
            "title": self.opts.verbose_name,
            "opts": self.opts,
            "days": days,
            "periods": PERIODS,
            "stats": collect_statistics(days),
        }
        return TemplateResponse(request, "admin/tasks/statistics.html", context)
