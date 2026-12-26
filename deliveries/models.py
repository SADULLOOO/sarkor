import secrets
from datetime import timedelta

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from users.models import phone_validator

DEFAULT_DELIVERY_HOURS = 3


def generate_code():
    return f"{secrets.randbelow(10_000):04d}"


def generate_tracking_token():
    return secrets.token_urlsafe(16)


def default_deadline():
    return timezone.now() + timedelta(hours=DEFAULT_DELIVERY_HOURS)


class Delivery(models.Model):
    task = models.OneToOneField("tasks.Task", on_delete=models.CASCADE, related_name="delivery")

    from_address = models.CharField(max_length=255)
    from_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    from_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    to_address = models.CharField(max_length=255)
    to_latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    to_longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)

    cargo_photo = models.ImageField(upload_to="deliveries/cargo/")
    declared_value = models.DecimalField(_("declared value"), max_digits=10, decimal_places=2)
    recipient_name = models.CharField(max_length=100)
    recipient_phone = models.CharField(max_length=13, validators=[phone_validator])
    deadline = models.DateTimeField(default=default_deadline)

    pickup_code = models.CharField(max_length=4, default=generate_code)
    delivery_code = models.CharField(max_length=4, default=generate_code)
    tracking_token = models.CharField(max_length=32, unique=True, default=generate_tracking_token)

    pickup_photo = models.ImageField(upload_to="deliveries/pickup/", blank=True)
    handover_photo = models.ImageField(upload_to="deliveries/handover/", blank=True)
    picked_up_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    wrong_code_attempts = models.PositiveSmallIntegerField(default=0)
    flagged_at = models.DateTimeField(null=True, blank=True)
    deadline_alert_sent_at = models.DateTimeField(null=True, blank=True)
    signal_alert_at = models.DateTimeField(null=True, blank=True)
    stop_alert_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("delivery")
        verbose_name_plural = _("deliveries")

    def __str__(self):
        return f"Delivery for task #{self.task_id}"


class LocationPoint(models.Model):
    delivery = models.ForeignKey(Delivery, on_delete=models.CASCADE, related_name="locations")
    latitude = models.FloatField()
    longitude = models.FloatField()
    accuracy = models.PositiveIntegerField(_("accuracy, meters"), null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["delivery", "-created_at"])]
