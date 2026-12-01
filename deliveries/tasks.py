from celery import shared_task

from . import services


@shared_task
def check_delivery_deadlines():
    return services.check_deadlines()
