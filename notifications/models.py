from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Notification(models.Model):
    class Kind(models.TextChoices):
        URGENT_TASK = "urgent_task", _("New urgent task")
        NEW_RESPONSE = "new_response", _("New response")
        SELECTED = "selected", _("You were selected")
        CHAT_MESSAGE = "chat_message", _("New message")
        DELIVERY_STATUS = "delivery_status", _("Delivery status")
        VERIFICATION = "verification", _("Passport check")
        VACANCY = "vacancy", _("Vacancy")
        MODERATION = "moderation", _("Moderator decision")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    kind = models.CharField(max_length=30, choices=Kind.choices)
    title = models.CharField(max_length=150)
    body = models.CharField(max_length=500, blank=True)
    data = models.JSONField(default=dict, blank=True)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user}: {self.title}"


class PushSubscription(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="push_subscriptions"
    )
    endpoint = models.URLField(max_length=500, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user}: {self.endpoint[:40]}"


class NotificationSettings(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_settings"
    )
    disabled_kinds = models.JSONField(default=list, blank=True)
    quiet_hours_start = models.TimeField(null=True, blank=True)
    quiet_hours_end = models.TimeField(null=True, blank=True)

    def __str__(self):
        return f"Settings of {self.user}"

    def is_quiet_now(self, now_time):
        start = self.quiet_hours_start
        end = self.quiet_hours_end
        if start is None or end is None:
            return False
        if start <= end:
            return start <= now_time < end
        # For example 22:00 - 07:00, goes over midnight.
        return now_time >= start or now_time < end

    def allows(self, kind, now_time):
        if kind in self.disabled_kinds:
            return False
        return not self.is_quiet_now(now_time)
