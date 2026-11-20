from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from tasks.models import Response


class Conversation(models.Model):
    """A chat between a customer and an executor about one response (or vacancy application)."""

    task_response = models.OneToOneField(
        "tasks.Response", on_delete=models.CASCADE, null=True, blank=True, related_name="conversation"
    )
    vacancy_application = models.OneToOneField(
        "vacancies.VacancyApplication",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="conversation",
    )
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    executor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"Chat #{self.pk}"

    def has_participant(self, user):
        return user.id in (self.customer_id, self.executor_id)

    def contacts_are_open(self):
        if self.task_response_id:
            return self.task_response.status == Response.Status.ACCEPTED
        if self.vacancy_application_id:
            return self.vacancy_application.status == "invited"
        return False


class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    text = models.TextField(_("text"), max_length=2000, blank=True)
    photo = models.ImageField(upload_to="chat/", blank=True)
    is_masked = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author}: {self.text[:30]}"
