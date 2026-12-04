from django.apps import AppConfig


class InstitutionsConfig(AppConfig):
    name = "apps.institutions"
    verbose_name = "Instituciones"

    def ready(self):
        from apps.institutions.models import InstitutionMembership
        from apps.licensing.registry import register_resource

        register_resource(
            "users",
            plan_field="max_users",
            label="usuarios",
            counter=lambda inst: InstitutionMembership.objects.filter(institution=inst, is_active=True).count(),
        )
