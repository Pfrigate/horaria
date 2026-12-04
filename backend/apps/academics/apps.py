from django.apps import AppConfig


class AcademicsConfig(AppConfig):
    name = "apps.academics"
    verbose_name = "Académico"

    def ready(self):
        from apps.academics.models import AcademicPeriod, Teacher
        from apps.licensing.registry import register_resource

        register_resource(
            "teachers",
            plan_field="max_teachers",
            override_field="max_teachers_override",
            label="docentes",
            counter=lambda inst: Teacher.objects.filter(institution=inst, is_active=True).count(),
        )
        register_resource(
            "academic_periods",
            plan_field="max_academic_periods",
            label="periodos académicos",
            counter=lambda inst: AcademicPeriod.objects.filter(institution=inst, is_active=True).count(),
        )
