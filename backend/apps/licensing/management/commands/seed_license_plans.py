"""Crea los planes iniciales y asigna licencia DEMO a instituciones sin licencia.

Los límites se toman de argumentos o variables de entorno (DEMO_MAX_TEACHERS, ...);
no hay constantes de negocio repartidas por el código. Es idempotente: no sobrescribe
planes existentes salvo con --update.
"""

import os

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.licensing.models import LicensePlan
from apps.licensing.services import assign_demo_license


def _env_int(name, default):
    raw = os.environ.get(name)
    return default if raw in (None, "") else int(raw)


class Command(BaseCommand):
    help = "Crea los planes de licencia iniciales y asigna DEMO a instituciones sin licencia."

    def add_arguments(self, parser):
        parser.add_argument("--demo-max-teachers", type=int, default=_env_int("DEMO_MAX_TEACHERS", 5))
        parser.add_argument("--demo-max-users", type=int, default=_env_int("DEMO_MAX_USERS", 3))
        parser.add_argument("--demo-max-periods", type=int, default=_env_int("DEMO_MAX_PERIODS", 1))
        parser.add_argument("--demo-max-schedules", type=int, default=_env_int("DEMO_MAX_SCHEDULES", 3))
        parser.add_argument("--demo-days", type=int, default=_env_int("DEMO_DURATION_DAYS", 30))
        parser.add_argument("--update", action="store_true", help="Sobrescribe los valores de planes existentes.")
        parser.add_argument("--assign-demo", action="store_true", help="Asigna DEMO a instituciones sin licencia.")

    def handle(self, *args, **o):
        plans = [
            dict(code="DEMO", name="Demo", is_demo=True, description="Prueba gratuita con límites reducidos.",
                 max_teachers=o["demo_max_teachers"], max_users=o["demo_max_users"], max_institutions=1,
                 max_academic_periods=o["demo_max_periods"], max_schedules=o["demo_max_schedules"],
                 allow_exports=False, allow_advanced_constraints=False, allow_schedule_generation=True,
                 duration_days=o["demo_days"]),
            dict(code="BASIC", name="Básico", max_teachers=50, max_users=10, max_institutions=1,
                 max_academic_periods=4, max_schedules=20, allow_exports=True, allow_advanced_constraints=False,
                 allow_schedule_generation=True, duration_days=365),
            dict(code="PRO", name="Profesional", max_teachers=300, max_users=50, max_institutions=3,
                 max_academic_periods=None, max_schedules=None, allow_exports=True,
                 allow_advanced_constraints=True, allow_schedule_generation=True, duration_days=365),
            dict(code="ENTERPRISE", name="Empresarial", max_teachers=None, max_users=None, max_institutions=None,
                 max_academic_periods=None, max_schedules=None, allow_exports=True,
                 allow_advanced_constraints=True, allow_schedule_generation=True, duration_days=None),
        ]
        with transaction.atomic():
            for data in plans:
                code = data.pop("code")
                if o["update"]:
                    _, created = LicensePlan.objects.update_or_create(code=code, defaults=data)
                else:
                    _, created = LicensePlan.objects.get_or_create(code=code, defaults=data)
                self.stdout.write(f"{'creado' if created else 'existente'}: {code}")
            if o["assign_demo"]:
                from apps.institutions.models import Institution

                n = 0
                for inst in Institution.objects.filter(license__isnull=True):
                    assign_demo_license(inst)
                    n += 1
                self.stdout.write(f"licencias DEMO asignadas: {n}")
