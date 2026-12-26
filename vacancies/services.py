from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from core.exceptions import WrongStatus
from notifications import events

from .models import PUBLISH_DAYS, Vacancy, VacancyApplication


def _check_owner(vacancy, user):
    if vacancy.employer_id != user.id:
        raise PermissionDenied(_("This is not your vacancy."))


def extend(vacancy, user):
    _check_owner(vacancy, user)
    if vacancy.removed_at:
        raise WrongStatus(_("This vacancy was removed by a moderator."))
    # Extending an expired vacancy counts from today, not from the old date.
    start = max(vacancy.expires_at, timezone.now())
    vacancy.expires_at = start + timedelta(days=PUBLISH_DAYS)
    vacancy.status = Vacancy.Status.ACTIVE
    vacancy.save(update_fields=["expires_at", "status"])
    return vacancy


def close(vacancy, user):
    _check_owner(vacancy, user)
    vacancy.status = Vacancy.Status.CLOSED
    vacancy.save(update_fields=["status"])
    return vacancy


def apply(vacancy, applicant, cover_text=""):
    if not vacancy.is_open():
        raise WrongStatus(_("The vacancy is closed."))
    if vacancy.employer_id == applicant.id:
        raise PermissionDenied(_("You can't apply to your own vacancy."))

    try:
        with transaction.atomic():
            application = VacancyApplication.objects.create(
                vacancy=vacancy, applicant=applicant, cover_text=cover_text
            )
    except IntegrityError as exc:
        raise ValidationError(_("You have already applied.")) from exc

    events.vacancy_application(application)
    return application


def change_application_status(application, user, status):
    _check_owner(application.vacancy, user)
    if status not in (VacancyApplication.Status.INVITED, VacancyApplication.Status.REJECTED):
        raise ValidationError({"status": [_("Choose invited or rejected.")]})

    application.status = status
    application.save(update_fields=["status"])
    events.vacancy_application_status(application)
    return application
