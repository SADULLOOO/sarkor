from django.core.management.base import BaseCommand

from deliveries.services import check_deadlines


class Command(BaseCommand):
    help = "Warn customers about late deliveries and flag them for moderators."

    def handle(self, *args, **options):
        count = check_deadlines()
        self.stdout.write(f"Late deliveries: {count}")
