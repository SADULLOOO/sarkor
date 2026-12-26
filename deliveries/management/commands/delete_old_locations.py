from django.core.management.base import BaseCommand

from deliveries.tracking import delete_old_locations


class Command(BaseCommand):
    help = "Delete courier locations older than 30 days."

    def handle(self, *args, **options):
        self.stdout.write(f"Deleted locations: {delete_old_locations()}")
