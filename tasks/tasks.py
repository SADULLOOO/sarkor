from celery import shared_task

from notifications import events
from users.models import User

from . import services
from .models import Task

WIDEN_URGENT_AFTER = 10 * 60


@shared_task
def close_stale_tasks():
    return services.close_stale_tasks()


def _available_executors(task):
    return (
        User.objects.filter(
            is_executor=True,
            is_blocked=False,
            is_active=True,
            executor_profile__available_now=True,
            executor_profile__categories=task.category,
        )
        .exclude(id=task.customer_id)
        .distinct()
    )


@shared_task
def broadcast_urgent_task(task_id):
    task = Task.objects.select_related("category").get(pk=task_id)
    executors = _available_executors(task).filter(executor_profile__districts=task.district)

    count = 0
    for executor in executors:
        events.urgent_task(task, executor)
        count += 1
    return count


@shared_task
def widen_urgent_task(task_id):
    """Nobody responded in 10 minutes: tell free executors from the other districts too."""
    task = Task.objects.select_related("category").get(pk=task_id)
    if task.status != Task.Status.OPEN or task.responses.exists():
        return 0

    executors = _available_executors(task).exclude(executor_profile__districts=task.district)
    count = 0
    for executor in executors:
        events.urgent_task(task, executor)
        count += 1
    return count
