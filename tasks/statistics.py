from datetime import timedelta
from statistics import median

from django.db.models import Count, Min
from django.utils import timezone

from deliveries.models import Delivery
from users.models import User
from vacancies.models import Vacancy

from .models import Task

PERIODS = (7, 30, 90)


def _percent(part, total):
    if not total:
        return 0
    return round(part * 100 / total)


def _median_minutes_to_response(tasks):
    """Half of the tasks with responses got the first one faster than this."""
    minutes = []
    for created_at, first in tasks.exclude(first_response=None).values_list("created_at", "first_response"):
        minutes.append((first - created_at).total_seconds() / 60)
    if not minutes:
        return None
    return round(median(minutes))


def collect_statistics(days):
    since = timezone.now() - timedelta(days=days)
    users = User.objects.filter(date_joined__gte=since, is_staff=False)
    tasks = Task.objects.filter(created_at__gte=since)
    with_first_response = tasks.annotate(first_response=Min("responses__created_at"))

    total = tasks.count()
    done = tasks.filter(status__in=[Task.Status.COMPLETED, Task.Status.CLOSED]).count()
    cancelled = tasks.filter(status=Task.Status.CANCELLED).count()
    without_responses = with_first_response.filter(first_response=None).count()

    return {
        "users": users.count(),
        "executors": users.filter(is_executor=True).count(),
        "tasks": total,
        "done": done,
        "done_percent": _percent(done, total),
        "cancelled": cancelled,
        "cancelled_percent": _percent(cancelled, total),
        "without_responses": without_responses,
        "without_responses_percent": _percent(without_responses, total),
        "minutes_to_response": _median_minutes_to_response(with_first_response),
        "minutes_to_response_urgent": _median_minutes_to_response(
            with_first_response.filter(type=Task.Type.URGENT)
        ),
        "deliveries": Delivery.objects.filter(task__created_at__gte=since).count(),
        "vacancies": Vacancy.objects.filter(created_at__gte=since).count(),
        "by_category": _count_by(tasks, "category__name_ru"),
        "by_district": _count_by(tasks, "district__name_ru"),
    }


def _count_by(tasks, field):
    rows = tasks.order_by().values_list(field).annotate(count=Count("id")).order_by("-count", field)
    return list(rows)
