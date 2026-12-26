from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class Complaint(models.Model):
    class Reason(models.TextChoices):
        FRAUD = "fraud", _("Fraud or prepayment request")
        NO_SHOW = "no_show", _("Did not come")
        BAD_WORK = "bad_work", _("Bad work")
        RUDE = "rude", _("Rude behaviour")
        FAKE = "fake", _("Fake task or vacancy")
        PROHIBITED = "prohibited", _("Prohibited content")
        OTHER = "other", _("Other")

    class Status(models.TextChoices):
        NEW = "new", _("New")
        CONFIRMED = "confirmed", _("Confirmed")
        REJECTED = "rejected", _("Rejected")

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="complaints_sent"
    )
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="complaints_received",
    )
    task = models.ForeignKey("tasks.Task", on_delete=models.CASCADE, null=True, blank=True)
    vacancy = models.ForeignKey("vacancies.Vacancy", on_delete=models.CASCADE, null=True, blank=True)
    reason = models.CharField(max_length=20, choices=Reason.choices)
    text = models.TextField(max_length=1000, blank=True)

    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW, db_index=True)
    resolution = models.CharField(max_length=255, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Complaint #{self.pk} ({self.get_reason_display()})"


class RiskSignal(models.Model):
    class Kind(models.TextChoices):
        NEW_ACCOUNT_VALUABLE = "new_account_valuable", _("New account and a valuable order")
        CANCELLATIONS = "cancellations", _("Too many cancellations")
        COMPLAINT = "complaint", _("Complaint")
        CONFIRMED_COMPLAINT = "confirmed_complaint", _("Confirmed complaint")
        STOP_WORDS = "stop_words", _("Stop words in chat")
        CARD_IN_CHAT = "card_in_chat", _("Card number in chat")
        SHARED_DEVICE = "shared_device", _("Several accounts on one device")
        WRONG_CODES = "wrong_codes", _("Wrong delivery codes")
        LATE_DELIVERY = "late_delivery", _("Delivery deadline missed")
        PROHIBITED_TEXT = "prohibited_text", _("Prohibited content")

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="risk_signals")
    task = models.ForeignKey("tasks.Task", on_delete=models.SET_NULL, null=True, blank=True)
    vacancy = models.ForeignKey("vacancies.Vacancy", on_delete=models.SET_NULL, null=True, blank=True)
    kind = models.CharField(max_length=30, choices=Kind.choices)
    score = models.PositiveSmallIntegerField()
    details = models.JSONField(default=dict, blank=True)
    is_reviewed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user}: {self.get_kind_display()} (+{self.score})"


class BlacklistEntry(models.Model):
    phone = models.CharField(max_length=13, blank=True, db_index=True)
    passport_hash = models.CharField(max_length=64, blank=True, db_index=True)
    device_fingerprint = models.CharField(max_length=128, blank=True, db_index=True)
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = _("blacklist")

    def __str__(self):
        return self.phone or self.device_fingerprint or self.passport_hash


class UserDevice(models.Model):
    """Devices a user logged in from. Needed to find several accounts on one phone."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="devices")
    fingerprint = models.CharField(max_length=128, db_index=True)
    last_seen = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "fingerprint"], name="unique_user_device"),
        ]
