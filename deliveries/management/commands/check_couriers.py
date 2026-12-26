from django.core.management.base import BaseCommand

from deliveries.tracking import check_couriers


class Command(BaseCommand):
    help = "Warn about couriers with no signal or a long stop."

    def handle(self, *args, **options):
        self.stdout.write(f"Alerts: {check_couriers()}")
