from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "apps.audit"
    verbose_name = "Auditoría"

    def ready(self):
        from apps.audit import signals  # noqa: F401

        signals.connect_all()
