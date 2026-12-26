from celery import shared_task

from . import services, tracking


@shared_task
def check_delivery_deadlines():
    return services.check_deadlines()


@shared_task
def check_couriers():
    return tracking.check_couriers()


@shared_task
def delete_old_locations():
    return tracking.delete_old_locations()
