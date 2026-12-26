from django.utils import translation
from django.utils.translation import gettext as _

from .models import Notification
from .services import notify


def new_response(response):
    customer = response.task.customer
    with translation.override(customer.language):
        title = _("New response to your task")
        body = _("%(name)s offers %(price)s somoni") % {
            "name": response.executor.name,
            "price": response.price,
        }
    notify(customer, Notification.Kind.NEW_RESPONSE, title, body, {"task_id": response.task_id})


def executor_selected(task):
    executor = task.executor
    with translation.override(executor.language):
        title = _("You were selected")
        body = _("The customer chose you for task #%(id)s") % {"id": task.id}
    notify(executor, Notification.Kind.SELECTED, title, body, {"task_id": task.id}, sms_fallback=True)


def chat_message(message):
    conversation = message.conversation
    if message.author_id == conversation.customer_id:
        receiver = conversation.executor
    else:
        receiver = conversation.customer

    with translation.override(receiver.language):
        title = _("New message from %(name)s") % {"name": message.author.name}
    body = message.text[:100]
    notify(receiver, Notification.Kind.CHAT_MESSAGE, title, body, {"conversation_id": conversation.id})


def delivery_status(delivery):
    customer = delivery.task.customer
    with translation.override(customer.language):
        if delivery.delivered_at:
            title = _("Delivery handed over")
        else:
            title = _("Courier picked up the cargo")
    notify(customer, Notification.Kind.DELIVERY_STATUS, title, "", {"delivery_id": delivery.id})


def courier_signal_lost(delivery):
    customer = delivery.task.customer
    with translation.override(customer.language):
        title = _("The courier is not on the map")
        body = _("There is no signal from the courier's phone. You can call the courier.")
    notify(customer, Notification.Kind.DELIVERY_STATUS, title, body, {"delivery_id": delivery.id})


def courier_stopped(delivery):
    customer = delivery.task.customer
    with translation.override(customer.language):
        title = _("The courier has stopped")
        body = _("The courier has been in one place for 15 minutes. You can call the courier.")
    notify(customer, Notification.Kind.DELIVERY_STATUS, title, body, {"delivery_id": delivery.id})


def verification_decided(verification):
    user = verification.user
    with translation.override(user.language):
        if verification.status == "approved":
            title = _("Your identity is verified")
            body = ""
        else:
            title = _("Documents were rejected")
            body = verification.reject_reason
    notify(user, Notification.Kind.VERIFICATION, title, body, {"verification_id": verification.id})


def urgent_task(task, executor):
    with translation.override(executor.language):
        title = _("Urgent task: %(category)s") % {"category": task.category.name}
    body = task.description[:100]
    notify(executor, Notification.Kind.URGENT_TASK, title, body, {"task_id": task.id})


def vacancy_application(application):
    employer = application.vacancy.employer
    with translation.override(employer.language):
        title = _("New application: %(title)s") % {"title": application.vacancy.title}
    body = application.applicant.name
    notify(employer, Notification.Kind.VACANCY, title, body, {"vacancy_id": application.vacancy_id})


def vacancy_application_status(application):
    applicant = application.applicant
    with translation.override(applicant.language):
        if application.status == "invited":
            title = _("You are invited: %(title)s") % {"title": application.vacancy.title}
        else:
            title = _("The employer declined: %(title)s") % {"title": application.vacancy.title}
    notify(applicant, Notification.Kind.VACANCY, title, "", {"vacancy_id": application.vacancy_id})


def content_removed(user, content_title):
    with translation.override(user.language):
        title = _("A moderator removed your post")
        body = _("It breaks the rules of the site: %(title)s") % {"title": content_title}
    notify(user, Notification.Kind.MODERATION, title, body)
