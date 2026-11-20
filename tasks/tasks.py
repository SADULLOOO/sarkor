from celery import shared_task

from . import services


@shared_task
def close_stale_tasks():
    return services.close_stale_tasks()
