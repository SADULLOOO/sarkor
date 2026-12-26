import uuid
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.db import models
from django.utils.translation import gettext_lazy as _

from .storage import private_storage


class PlatformSettings(models.Model):
    """Thresholds the admin can change without a release. There is only one row."""

    CACHE_KEY = "platform-settings"

    newbie_budget_limit = models.DecimalField(
        _("max task budget for newbies"), max_digits=10, decimal_places=2, default=Decimal("500")
    )
    valuable_cargo_limit = models.DecimalField(
        _("valuable cargo from"), max_digits=10, decimal_places=2, default=Decimal("500")
    )
    max_responses_per_task = models.PositiveSmallIntegerField(_("max responses per task"), default=15)
    max_task_photos = models.PositiveSmallIntegerField(_("max photos per task"), default=5)
    cancellations_limit = models.PositiveSmallIntegerField(
        _("cancellations in 30 days before a warning"), default=3
    )
    review_days = models.PositiveSmallIntegerField(_("days to leave a review"), default=14)

    class Meta:
        verbose_name = _("platform settings")
        verbose_name_plural = _("platform settings")

    def __str__(self):
        return str(_("Platform settings"))

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        cache.delete(self.CACHE_KEY)

    @classmethod
    def load(cls):
        obj = cache.get(cls.CACHE_KEY)
        if obj is None:
            obj, _created = cls.objects.get_or_create(pk=1)
            cache.set(cls.CACHE_KEY, obj, 60)
        return obj


class AuditLog(models.Model):
    """What staff did and saw. Rows are never edited or deleted."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+"
    )
    action = models.CharField(max_length=50, db_index=True)
    object_type = models.CharField(max_length=50)
    object_id = models.CharField(max_length=50)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("audit log entry")
        verbose_name_plural = _("audit log")

    def __str__(self):
        return f"{self.actor} {self.action} {self.object_type}#{self.object_id}"

    @classmethod
    def record(cls, actor, action, obj, **details):
        return cls.objects.create(
            actor=actor,
            action=action,
            object_type=obj._meta.model_name,
            object_id=str(obj.pk),
            details=details,
        )


def screenshot_upload_to(instance, filename):
    extension = filename.rsplit(".", 1)[-1].lower()
    return f"problems/{uuid.uuid4().hex}.{extension}"


class ProblemReport(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    text = models.TextField(_("text"), max_length=2000)
    # A screenshot can show someone's phone or address, so it has no public link.
    screenshot = models.ImageField(upload_to=screenshot_upload_to, storage=private_storage, blank=True)
    page = models.CharField(max_length=500, blank=True)
    browser = models.CharField(max_length=300, blank=True)
    is_fixed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("problem report")
        verbose_name_plural = _("problem reports")

    def __str__(self):
        return f"#{self.pk} {self.text[:40]}"
