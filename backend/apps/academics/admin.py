from django.contrib import admin

from apps.academics.models import (
    AcademicGroup,
    AcademicPeriod,
    Classroom,
    Subject,
    Teacher,
    TeachingAssignment,
    TimeSlot,
)


class ScopedAdmin(admin.ModelAdmin):
    list_filter = ["institution", "is_active"]
    autocomplete_fields = ["institution"]


@admin.register(AcademicPeriod)
class AcademicPeriodAdmin(ScopedAdmin):
    list_display = ["name", "code", "institution", "start_date", "end_date", "is_active"]
    search_fields = ["name", "code"]


@admin.register(AcademicGroup)
class AcademicGroupAdmin(ScopedAdmin):
    list_display = ["code", "name", "institution", "academic_period", "shift", "educational_program", "is_active"]
    list_filter = ScopedAdmin.list_filter + ["shift"]
    search_fields = ["code", "name"]


@admin.register(Subject)
class SubjectAdmin(ScopedAdmin):
    list_display = ["name", "code", "institution", "hours_per_week", "session_duration", "is_active"]
    search_fields = ["name", "code"]


@admin.register(Teacher)
class TeacherAdmin(ScopedAdmin):
    list_display = ["employee_number", "last_name", "first_name", "institution", "is_active"]
    search_fields = ["employee_number", "first_name", "last_name", "email"]


@admin.register(Classroom)
class ClassroomAdmin(ScopedAdmin):
    list_display = ["building", "code", "name", "institution", "capacity", "classroom_type", "is_active"]
    search_fields = ["building", "code", "name"]


@admin.register(TeachingAssignment)
class TeachingAssignmentAdmin(ScopedAdmin):
    list_display = ["subject", "academic_group", "teacher", "required_hours", "academic_period", "is_active"]
    autocomplete_fields = ["institution", "teacher", "subject", "academic_group", "classroom", "academic_period"]


@admin.register(TimeSlot)
class TimeSlotAdmin(ScopedAdmin):
    list_display = ["institution", "weekday", "start_time", "end_time", "is_active"]
