import csv
import io

from django.db.models import Count
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django_filters import rest_framework as filters
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.academics.models import AcademicGroup, Classroom, Teacher
from apps.common.permissions import InstitutionRolePermission
from apps.common.roles import Role
from apps.common.views import TenantContextMixin, TenantScopedViewSet
from apps.licensing.services import LicenseValidationService
from apps.scheduling import services
from apps.scheduling.models import Schedule, ScheduleGeneration, ScheduleSession, SchedulingConfiguration
from apps.scheduling.serializers import (
    GenerationRequestSerializer,
    ScheduleDetailSerializer,
    ScheduleGenerationSerializer,
    ScheduleSerializer,
    ScheduleSessionSerializer,
    SchedulingConfigurationSerializer,
)
from integrations.solver.dto import SolverConfig
from integrations.solver.options import normalize_hard_options


class SchedulingConfigurationViewSet(TenantScopedViewSet):
    queryset = SchedulingConfiguration.objects.select_related("academic_period")
    serializer_class = SchedulingConfigurationSerializer
    filterset_fields = ["academic_period", "is_active"]
    search_fields = ["name"]

    def _check_advanced(self, serializer):
        opts = normalize_hard_options(serializer.validated_data.get(
            "hard_constraints_options", getattr(serializer.instance, "hard_constraints_options", {})))
        if SolverConfig(**opts).uses_advanced_constraints:
            LicenseValidationService.check_feature(self.request.institution, "advanced_constraints")

    def perform_create(self, serializer):
        self._check_advanced(serializer)
        super().perform_create(serializer)

    def perform_update(self, serializer):
        self._check_advanced(serializer)
        super().perform_update(serializer)


class GenerationThrottle(ScopedRateThrottle):
    def allow_request(self, request, view):
        if getattr(view, "action", None) != "create":
            return True
        return super().allow_request(request, view)


class ScheduleGenerationViewSet(TenantContextMixin, mixins.CreateModelMixin, mixins.ListModelMixin,
                                mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ScheduleGenerationSerializer
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    throttle_scope = "generation"
    filterset_fields = ["academic_period", "configuration", "status", "solver_status"]
    ordering_fields = ["created_at", "finished_at"]

    def get_throttles(self):
        return [GenerationThrottle()] + [t for t in super().get_throttles() if not isinstance(t, ScopedRateThrottle)]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ScheduleGeneration.objects.none()
        return ScheduleGeneration.objects.filter(institution=self.request.institution)

    @extend_schema(request=GenerationRequestSerializer, responses={202: ScheduleGenerationSerializer})
    def create(self, request, *args, **kwargs):
        ser = GenerationRequestSerializer(data=request.data, context={"institution": request.institution})
        ser.is_valid(raise_exception=True)
        gen = services.request_generation(
            institution=request.institution, user=request.user, configuration=ser.validated_data["configuration"]
        )
        gen.refresh_from_db()
        return Response(ScheduleGenerationSerializer(gen).data, status=status.HTTP_202_ACCEPTED)

    @extend_schema(request=None, responses=ScheduleGenerationSerializer)
    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        gen = services.cancel_generation(self.get_object(), user=request.user)
        return Response(ScheduleGenerationSerializer(gen).data)


class SessionFilter(filters.FilterSet):
    class Meta:
        model = ScheduleSession
        fields = ["teacher", "subject", "academic_group", "classroom", "weekday", "shift"]


class ScheduleViewSet(TenantContextMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    action_roles = {"publish": Role.COORDINATOR, "archive": Role.COORDINATOR}
    filterset_fields = ["academic_period", "status", "version"]
    ordering_fields = ["created_at", "version"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Schedule.objects.none()
        return (
            Schedule.objects.filter(institution=self.request.institution)
            .select_related("generation")
            .annotate(session_count=Count("sessions"))
            .order_by("-created_at")
        )

    def get_serializer_class(self):
        return ScheduleDetailSerializer if self.action == "retrieve" else ScheduleSerializer

    def _sessions(self, schedule, **filters_):
        qs = schedule.sessions.select_related("teacher", "subject", "academic_group", "classroom").filter(**filters_)
        qs = SessionFilter(self.request.query_params, queryset=qs).qs
        page = self.paginate_queryset(qs)
        if page is not None:
            return self.get_paginated_response(ScheduleSessionSerializer(page, many=True).data)
        return Response(ScheduleSessionSerializer(qs, many=True).data)

    @extend_schema(responses=ScheduleSessionSerializer(many=True))
    @action(detail=True, methods=["get"])
    def sessions(self, request, pk=None):
        return self._sessions(self.get_object())

    @extend_schema(responses=ScheduleSessionSerializer(many=True))
    @action(detail=True, methods=["get"], url_path=r"by-teacher/(?P<teacher_id>[0-9a-f-]+)")
    def by_teacher(self, request, pk=None, teacher_id=None):
        schedule = self.get_object()
        teacher = get_object_or_404(Teacher, pk=teacher_id, institution=request.institution)
        return self._sessions(schedule, teacher=teacher)

    @extend_schema(responses=ScheduleSessionSerializer(many=True))
    @action(detail=True, methods=["get"], url_path=r"by-group/(?P<group_id>[0-9a-f-]+)")
    def by_group(self, request, pk=None, group_id=None):
        schedule = self.get_object()
        group = get_object_or_404(AcademicGroup, pk=group_id, institution=request.institution)
        return self._sessions(schedule, academic_group=group)

    @extend_schema(responses=ScheduleSessionSerializer(many=True))
    @action(detail=True, methods=["get"], url_path=r"by-classroom/(?P<classroom_id>[0-9a-f-]+)")
    def by_classroom(self, request, pk=None, classroom_id=None):
        schedule = self.get_object()
        classroom = get_object_or_404(Classroom, pk=classroom_id, institution=request.institution)
        return self._sessions(schedule, classroom=classroom)

    @extend_schema(request=None, responses=ScheduleSerializer)
    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        schedule = services.publish_schedule(self.get_object(), user=request.user)
        return Response(ScheduleSerializer(self.get_queryset().get(pk=schedule.pk)).data)

    @extend_schema(request=None, responses=ScheduleSerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        schedule = services.archive_schedule(self.get_object(), user=request.user)
        return Response(ScheduleSerializer(self.get_queryset().get(pk=schedule.pk)).data)

    @extend_schema(parameters=[OpenApiParameter("fmt", str, enum=["csv", "json"])], responses={200: bytes})
    @action(detail=True, methods=["get"])
    def export(self, request, pk=None):
        """Exportación protegida por licencia (allow_exports)."""
        schedule = self.get_object()
        LicenseValidationService.check_feature(request.institution, "exports")
        rows = ScheduleSessionSerializer(
            schedule.sessions.select_related("teacher", "subject", "academic_group", "classroom"), many=True
        ).data
        if request.query_params.get("fmt", "csv") == "json":
            return Response({"schedule": ScheduleDetailSerializer(self.get_queryset().get(pk=schedule.pk)).data,
                             "sessions": rows})
        buf = io.StringIO()
        cols = ["weekday", "start_time", "end_time", "duration", "group_code", "subject_name", "teacher_name",
                "classroom_code", "shift"]
        writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
        resp = HttpResponse("﻿" + buf.getvalue(), content_type="text/csv; charset=utf-8")
        resp["Content-Disposition"] = f'attachment; filename="horario_v{schedule.version}.csv"'
        return resp
