from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import PermissionDenied, ValidationError

from notifications import events
from safety import services as safety
from safety.models import RiskSignal
from tasks.models import Response
from vacancies.models import VacancyApplication

from .masking import has_card_number, mask_contacts
from .models import Conversation, Message


def get_or_create_for_response(response_id, user):
    response = Response.objects.select_related("task").filter(pk=response_id).first()
    if response is None:
        raise ValidationError({"response": [_("Response not found.")]})

    customer = response.task.customer
    if user.id not in (customer.id, response.executor_id):
        raise PermissionDenied

    conversation, _created = Conversation.objects.get_or_create(
        task_response=response,
        defaults={"customer": customer, "executor": response.executor},
    )
    return conversation


def get_or_create_for_application(application_id, user):
    application = VacancyApplication.objects.select_related("vacancy").filter(pk=application_id).first()
    if application is None:
        raise ValidationError({"application": [_("Application not found.")]})

    employer_id = application.vacancy.employer_id
    if user.id not in (employer_id, application.applicant_id):
        raise PermissionDenied

    conversation, _created = Conversation.objects.get_or_create(
        vacancy_application=application,
        defaults={"customer_id": employer_id, "executor_id": application.applicant_id},
    )
    return conversation


def send_message(conversation, author, text="", photo=None):
    if not conversation.has_participant(author):
        raise PermissionDenied
    text = text.strip()
    if not text and not photo:
        raise ValidationError({"text": [_("Write a message or attach a photo.")]})

    contacts_are_open = conversation.contacts_are_open()
    if safety.has_stop_words(text):
        safety.add_signal(author, RiskSignal.Kind.STOP_WORDS, conversation_id=conversation.id)
    elif not contacts_are_open and has_card_number(text):
        safety.add_signal(author, RiskSignal.Kind.CARD_IN_CHAT, conversation_id=conversation.id)

    is_masked = False
    if not contacts_are_open:
        text, is_masked = mask_contacts(text)

    message = Message.objects.create(
        conversation=conversation,
        author=author,
        text=text,
        photo=photo or "",
        is_masked=is_masked,
    )
    # Bump updated_at so the chat list is sorted by the last message.
    conversation.save(update_fields=["updated_at"])
    events.chat_message(message)
    return message


def mark_as_read(conversation, user):
    unread = conversation.messages.filter(read_at__isnull=True).exclude(author=user)
    return unread.update(read_at=timezone.now())
