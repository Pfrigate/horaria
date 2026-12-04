from django.apps import AppConfig


class SchedulingConfig(AppConfig):
    name = "apps.scheduling"
    verbose_name = "Horarios"

    def ready(self):
        from apps.licensing.registry import register_resource
        from apps.scheduling.models import ACTIVE_GENERATION_STATES, Schedule, ScheduleGeneration, ScheduleStatus

        def count(inst):
            schedules = Schedule.objects.filter(institution=inst).exclude(status=ScheduleStatus.ARCHIVED).count()
            in_flight = ScheduleGeneration.objects.filter(institution=inst, status__in=ACTIVE_GENERATION_STATES).count()
            return schedules + in_flight

        register_resource("schedules", plan_field="max_schedules", label="horarios", counter=count)
