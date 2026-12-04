from django.contrib import admin

from apps.institutions.models import Institution, InstitutionMembership
from apps.licensing.models import InstitutionLicense


class LicenseInline(admin.StackedInline):
    model = InstitutionLicense
    extra = 0
    readonly_fields = ["license_key", "created_at", "updated_at"]


class MembershipInline(admin.TabularInline):
    model = InstitutionMembership
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "is_active", "license_plan", "created_at"]
    list_filter = ["is_active"]
    search_fields = ["name", "code", "legal_name"]
    inlines = [LicenseInline, MembershipInline]

    @admin.display(description="Plan")
    def license_plan(self, obj):
        lic = getattr(obj, "license", None)
        return f"{lic.plan.code} ({lic.effective_status})" if lic else "—"


@admin.register(InstitutionMembership)
class MembershipAdmin(admin.ModelAdmin):
    list_display = ["user", "institution", "role", "is_active", "created_at"]
    list_filter = ["role", "is_active", "institution"]
    search_fields = ["user__email", "institution__name"]
    autocomplete_fields = ["user", "institution"]
