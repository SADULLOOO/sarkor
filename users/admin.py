from django.contrib import admin, messages
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.core.exceptions import PermissionDenied
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import APIException

from core.models import AuditLog

from . import services
from .forms import UserChangeForm, UserCreationForm
from .models import ExecutorProfile, PortfolioPhoto, User, Verification


class ExecutorProfileInline(admin.StackedInline):
    model = ExecutorProfile
    can_delete = False
    filter_horizontal = ("categories", "districts")
    readonly_fields = ("rating", "reviews_count", "completed_count")


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    inlines = [ExecutorProfileInline]

    def get_inlines(self, request, obj):
        return self.inlines if obj else []

    list_display = ("phone", "name", "is_customer", "is_executor", "trust_level", "is_blocked", "date_joined")
    list_filter = ("is_customer", "is_executor", "trust_level", "is_blocked", "is_staff")
    search_fields = ("phone", "name")
    ordering = ("-date_joined",)
    readonly_fields = ("date_joined", "last_login")

    fieldsets = (
        (None, {"fields": ("phone", "password")}),
        (_("Profile"), {"fields": ("name", "language")}),
        (_("Roles"), {"fields": ("is_customer", "is_executor")}),
        (_("Status"), {"fields": ("trust_level", "is_blocked", "is_active")}),
        (_("Permissions"), {"fields": ("is_staff", "is_superuser", "groups", "user_permissions")}),
        (_("Dates"), {"fields": ("date_joined", "last_login")}),
    )

    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": ("phone", "password1", "password2"),
            },
        ),
    )


class PortfolioPhotoInline(admin.TabularInline):
    model = PortfolioPhoto
    extra = 0


@admin.register(ExecutorProfile)
class ExecutorProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "rating", "completed_count", "available_now", "updated_at")
    list_filter = ("available_now", "categories", "districts")
    search_fields = ("user__phone", "user__name")
    filter_horizontal = ("categories", "districts")
    readonly_fields = ("rating", "reviews_count", "completed_count", "created_at", "updated_at")
    inlines = [PortfolioPhotoInline]


PASSPORT_FIELDS = ("passport_front", "passport_back", "selfie_with_passport")
IMAGE_STYLE = "max-height:260px;margin-right:8px"


@admin.register(Verification)
class VerificationAdmin(admin.ModelAdmin):
    change_form_template = "admin/users/verification/change_form.html"
    list_display = ("user", "status", "created_at", "moderator", "decided_at")
    list_filter = ("status",)
    search_fields = ("user__phone", "user__name")
    fields = ("user", "documents", "status", "reject_reason", "moderator", "created_at", "decided_at")
    readonly_fields = ("user", "documents", "status", "moderator", "created_at", "decided_at")

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        urls = [
            path(
                "<int:pk>/file/<str:field>/",
                self.admin_site.admin_view(self.passport_file_view),
                name="users_verification_file",
            ),
        ]
        return urls + super().get_urls()

    @admin.display(description=_("Documents"))
    def documents(self, obj):
        images = []
        for field in PASSPORT_FIELDS:
            url = reverse("admin:users_verification_file", args=[obj.pk, field])
            images.append(
                format_html(
                    '<a href="{}" target="_blank"><img src="{}" style="{}"></a>', url, url, IMAGE_STYLE
                )
            )
        return format_html("".join(["{}"] * len(images)), *images)

    def passport_file_view(self, request, pk, field):
        verification = get_object_or_404(Verification, pk=pk)
        if not self.has_view_permission(request, verification):
            raise PermissionDenied
        if field not in PASSPORT_FIELDS:
            raise Http404

        AuditLog.record(request.user, "view_passport", verification, field=field)
        return FileResponse(getattr(verification, field).open("rb"))

    def save_model(self, request, obj, form, change):
        # Only the approve/reject buttons change a verification, see response_change.
        pass

    def response_change(self, request, obj):
        try:
            if "_approve" in request.POST:
                services.approve_verification(obj.pk, request.user)
                self.message_user(request, _("Approved, the user is now verified."), messages.SUCCESS)
            elif "_reject" in request.POST:
                services.reject_verification(obj.pk, request.user, request.POST.get("reject_reason", ""))
                self.message_user(request, _("Rejected."), messages.WARNING)
            else:
                return super().response_change(request, obj)
        except APIException as exc:
            self.message_user(request, str(exc.detail), messages.ERROR)
            return HttpResponseRedirect(request.path)

        return HttpResponseRedirect(reverse("admin:users_verification_changelist") + "?status__exact=pending")
