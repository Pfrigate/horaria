from django.contrib import admin
from django.utils.html import format_html_join

from apps.licensing.models import InstitutionLicense, LicensePlan
from apps.licensing.services import LicenseValidationService, change_plan


@admin.register(LicensePlan)
class LicensePlanAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "is_demo", "is_active", "max_teachers", "max_users", "max_academic_periods",
                    "max_schedules", "max_institutions", "allow_schedule_generation", "allow_exports",
                    "allow_advanced_constraints", "duration_days"]
    list_editable = ["max_teachers", "max_users", "max_academic_periods", "max_schedules"]
    list_filter = ["is_demo", "is_active"]
    search_fields = ["name", "code"]


@admin.register(InstitutionLicense)
class InstitutionLicenseAdmin(admin.ModelAdmin):
    list_display = ["institution", "plan", "status", "effective_status", "expires_at", "usage_summary"]
    list_filter = ["status", "plan"]
    search_fields = ["institution__name", "license_key"]
    readonly_fields = ["license_key", "effective_status", "usage_detail", "created_at", "updated_at"]
    autocomplete_fields = ["institution"]

    @admin.display(description="Estado efectivo")
    def effective_status(self, obj):
        return obj.effective_status

    def _usage(self, obj):
        try:
            return LicenseValidationService.usage(obj.institution)
        except Exception:
            return {}

    @admin.display(description="Uso")
    def usage_summary(self, obj):
        parts = []
        for name, u in self._usage(obj).items():
            limit = "∞" if u["limit"] is None else u["limit"]
            parts.append(f"{u['label']} {u['current']}/{limit}{' ⚠' if u['reached'] else ''}")
        return " · ".join(parts)

    @admin.display(description="Utilización de la licencia")
    def usage_detail(self, obj):
        rows = [
            (u["label"], u["current"], "∞" if u["limit"] is None else u["limit"],
             "LÍMITE ALCANZADO" if u["reached"] else "")
            for u in self._usage(obj).values()
        ]
        return format_html_join("", "<div>{}: {} / {} <b style='color:#b00'>{}</b></div>", rows) or "—"

    def save_model(self, request, obj, form, change):
        if change and "plan" in form.changed_data:
            new_plan = obj.plan
            obj.plan = InstitutionLicense.objects.get(pk=obj.pk).plan
            super().save_model(request, obj, form, change)  # demás campos
            change_plan(obj, new_plan, by=request.user, reset_period="expires_at" not in form.changed_data)
        else:
            super().save_model(request, obj, form, change)
