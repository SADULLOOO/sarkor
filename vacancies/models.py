from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from catalog.models import TranslatedNameMixin

PUBLISH_DAYS = 30


def default_expires_at():
    return timezone.now() + timedelta(days=PUBLISH_DAYS)


class VacancyTemplate(TranslatedNameMixin):
    slug = models.SlugField(unique=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "name_ru"]


class Vacancy(models.Model):
    class Schedule(models.TextChoices):
        FULL_DAY = "full_day", _("Full day")
        SHIFT = "shift", _("Shifts")
        PART_TIME = "part_time", _("Part time")

    class Status(models.TextChoices):
        ACTIVE = "active", _("Active")
        CLOSED = "closed", _("Closed")

    employer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vacancies")
    template = models.ForeignKey(VacancyTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    title = models.CharField(_("position"), max_length=150)
    # Empty salary means "negotiable".
    salary = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    district = models.ForeignKey("catalog.District", on_delete=models.PROTECT, related_name="vacancies")
    schedule = models.CharField(max_length=20, choices=Schedule.choices)
    description = models.TextField(max_length=3000, blank=True)
    requirements = models.TextField(max_length=2000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)
    expires_at = models.DateTimeField(default=default_expires_at)
    text_checked_at = models.DateTimeField(null=True, blank=True, editable=False)
    removed_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name_plural = _("vacancies")

    def __str__(self):
        return self.title

    def is_open(self):
        return self.status == self.Status.ACTIVE and self.expires_at > timezone.now()


class VacancyApplication(models.Model):
    class Status(models.TextChoices):
        NEW = "new", _("New")
        INVITED = "invited", _("Invited")
        REJECTED = "rejected", _("Rejected")

    vacancy = models.ForeignKey(Vacancy, on_delete=models.CASCADE, related_name="applications")
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vacancy_applications"
    )
    cover_text = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.NEW)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(fields=["vacancy", "applicant"], name="one_application_per_vacancy"),
        ]

    def __str__(self):
        return f"{self.applicant} -> {self.vacancy}"
