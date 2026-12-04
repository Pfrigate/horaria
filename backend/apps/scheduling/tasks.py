from celery import shared_task

from apps.scheduling import services


@shared_task(name="scheduling.run_generation")
def run_generation(generation_id: str):
    services.execute_generation(generation_id)


@shared_task(name="scheduling.reap_stale_generations")
def reap_stale_generations_task():
    return services.reap_stale_generations()
