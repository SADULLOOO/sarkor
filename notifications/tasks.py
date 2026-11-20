from celery import shared_task

from core.sms import get_sms_provider

from . import services
from .models import Notification


@shared_task
def send_push(notification_id):
    notification = Notification.objects.select_related("user").filter(pk=notification_id).first()
    if notification is None:
        return 0
    return services.send_push(notification)


@shared_task
def send_sms_if_unread(notification_id):
    notification = Notification.objects.select_related("user").filter(pk=notification_id).first()
    if notification is None or notification.read_at:
        return False
    get_sms_provider().send(notification.user.phone, f"Sarkor: {notification.title}. {notification.body}")
    return True
