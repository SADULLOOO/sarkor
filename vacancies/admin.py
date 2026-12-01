from django.contrib import admin

from .models import Vacancy, VacancyApplication, VacancyTemplate


@admin.register(VacancyTemplate)
class VacancyTemplateAdmin(admin.ModelAdmin):
    list_display = ("name_ru", "name_tg", "slug", "position")
    list_editable = ("position",)


class ApplicationInline(admin.TabularInline):
    model = VacancyApplication
    extra = 0
    raw_id_fields = ("applicant",)


@admin.register(Vacancy)
class VacancyAdmin(admin.ModelAdmin):
    list_display = ("title", "employer", "district", "schedule", "salary", "status", "expires_at")
    list_filter = ("status", "schedule", "district")
    search_fields = ("title", "employer__phone")
    raw_id_fields = ("employer",)
    inlines = [ApplicationInline]
