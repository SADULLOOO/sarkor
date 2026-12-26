from django.core.management.base import BaseCommand

from safety.text_check import check_new_texts


class Command(BaseCommand):
    help = "Check new tasks and vacancies for prohibited content."

    def handle(self, *args, **options):
        self.stdout.write(f"Sent to moderators: {check_new_texts()}")
