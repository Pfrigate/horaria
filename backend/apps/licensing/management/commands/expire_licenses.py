from django.core.management.base import BaseCommand

from apps.licensing.services import expire_licenses


class Command(BaseCommand):
    help = "Marca como EXPIRED las licencias vencidas (programar en cron)."

    def handle(self, *args, **options):
        self.stdout.write(f"licencias expiradas: {expire_licenses()}")
