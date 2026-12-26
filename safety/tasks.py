from celery import shared_task

from .text_check import check_new_texts


@shared_task
def check_texts():
    return check_new_texts()
