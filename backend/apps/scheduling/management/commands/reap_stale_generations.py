from django.core.management.base import BaseCommand

from apps.scheduling.services import reap_stale_generations


class Command(BaseCommand):
    help = "Marca FAILED las generaciones RUNNING huérfanas (worker caído o tiempo límite)."

    def handle(self, *args, **options):
        self.stdout.write(f"generaciones recuperadas: {reap_stale_generations()}")
