from celery import shared_task

from apps.licensing.services import expire_licenses


@shared_task(name="licensing.expire_licenses")
def expire_licenses_task():
    return expire_licenses()
