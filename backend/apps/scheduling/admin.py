from django.contrib import admin

from apps.scheduling.models import Schedule, ScheduleGeneration, ScheduleSession, SchedulingConfiguration


@admin.register(SchedulingConfiguration)
class SchedulingConfigurationAdmin(admin.ModelAdmin):
    list_display = ["name", "institution", "academic_period", "solver_timeout_seconds", "solver_threads", "is_active"]
    list_filter = ["institution", "is_active"]
    search_fields = ["name"]


@admin.register(ScheduleGeneration)
class ScheduleGenerationAdmin(admin.ModelAdmin):
    list_display = ["id", "institution", "academic_period", "status", "solver_status", "score", "conflict_count",
                    "execution_time_ms", "created_at"]
    list_filter = ["status", "solver_status", "institution"]
    readonly_fields = [f.name for f in ScheduleGeneration._meta.fields]

    def has_add_permission(self, request):
        return False


class SessionInline(admin.TabularInline):
    model = ScheduleSession
    extra = 0
    can_delete = False
    readonly_fields = ["weekday", "start_time", "end_time", "academic_group", "subject", "teacher", "classroom"]
    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display = ["name", "institution", "academic_period", "version", "status", "score", "created_at"]
    list_filter = ["status", "institution"]
    readonly_fields = ["generation", "version", "score", "schedule_data", "created_by"]
    inlines = [SessionInline]
