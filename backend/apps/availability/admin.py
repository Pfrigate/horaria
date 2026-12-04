from django.contrib import admin

from apps.availability.models import TeacherAvailability


@admin.register(TeacherAvailability)
class TeacherAvailabilityAdmin(admin.ModelAdmin):
    list_display = ["teacher", "weekday", "start_time", "end_time", "availability_type", "is_active"]
    list_filter = ["institution", "weekday", "availability_type", "is_active"]
    search_fields = ["teacher__first_name", "teacher__last_name"]
    autocomplete_fields = ["institution", "teacher"]
