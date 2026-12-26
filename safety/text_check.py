from django.core.cache import cache
from django.utils import timezone

from ai.services import find_prohibited
from core.models import AuditLog
from notifications import events
from tasks.models import Task
from vacancies.models import Vacancy

from .models import RiskSignal
from .services import add_signal

BATCH_SIZE = 50
LOCK_KEY = "text-check"
LOCK_SECONDS = 15 * 60


def check_new_texts():
    """Send new and edited tasks and vacancies to AI. Bad ones go to moderators."""
    if not cache.add(LOCK_KEY, True, LOCK_SECONDS):
        return 0
    try:
        return _check_tasks() + _check_vacancies()
    finally:
        cache.delete(LOCK_KEY)


def _check_tasks():
    found = 0
    tasks = Task.objects.filter(status=Task.Status.OPEN, text_checked_at=None).select_related("customer")
    for task in tasks.order_by("id")[:BATCH_SIZE]:
        reason = find_prohibited(task.description)
        if reason is None:
            continue
        if reason:
            _tell_moderators(task.customer, reason, task.description, task=task)
            found += 1
        # If the text was edited meanwhile, it stays unchecked.
        same_text = Task.objects.filter(pk=task.pk, description=task.description)
        same_text.update(text_checked_at=timezone.now())
    return found


def _check_vacancies():
    found = 0
    vacancies = Vacancy.objects.filter(
        status=Vacancy.Status.ACTIVE, expires_at__gt=timezone.now(), text_checked_at=None
    ).select_related("employer")
    for vacancy in vacancies.order_by("id")[:BATCH_SIZE]:
        text = f"{vacancy.title}\n{vacancy.description}\n{vacancy.requirements}"
        reason = find_prohibited(text)
        if reason is None:
            continue
        if reason:
            _tell_moderators(vacancy.employer, reason, text, vacancy=vacancy)
            found += 1
        same_text = Vacancy.objects.filter(
            pk=vacancy.pk,
            title=vacancy.title,
            description=vacancy.description,
            requirements=vacancy.requirements,
        )
        same_text.update(text_checked_at=timezone.now())
    return found


def _tell_moderators(user, reason, text, task=None, vacancy=None):
    kind = RiskSignal.Kind.PROHIBITED_TEXT
    waiting = RiskSignal.objects.filter(kind=kind, is_reviewed=False, task=task, vacancy=vacancy)
    if not waiting.exists():
        add_signal(user, kind, task=task, vacancy=vacancy, reason=reason, text=text[:500])


def remove_content(signal, moderator):
    """Hide the task or vacancy of the signal. False if there is nothing to hide any more."""
    now = timezone.now()
    if signal.task:
        content = signal.task
        title = content.description[:50]
        removed = Task.objects.filter(pk=content.pk, status=Task.Status.OPEN).update(
            status=Task.Status.CANCELLED, cancelled_at=now
        )
    elif signal.vacancy:
        content = signal.vacancy
        title = content.title
        removed = Vacancy.objects.filter(pk=content.pk, removed_at=None).update(
            status=Vacancy.Status.CLOSED, removed_at=now
        )
    else:
        return False
    if not removed:
        return False

    signal.is_reviewed = True
    signal.save(update_fields=["is_reviewed"])
    AuditLog.record(moderator, "remove_content", content, signal_id=signal.id)
    events.content_removed(signal.user, title)
    return True
