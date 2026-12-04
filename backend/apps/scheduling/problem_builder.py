"""ORM -> DTOs de la integración. Única parte que consulta la base de datos para el solver."""

from apps.academics.models import Classroom, Teacher, TeachingAssignment, TimeSlot
from apps.availability.models import AvailabilityType, TeacherAvailability
from integrations.solver.dto import (
    AssignmentData,
    AvailabilityBlock,
    ClassroomData,
    ProblemInput,
    SolverConfig,
    TeacherData,
    TimeSlotData,
)
from integrations.solver.options import normalize_hard_options


def build_config(configuration) -> SolverConfig:
    opts = normalize_hard_options(configuration.hard_constraints_options)
    return SolverConfig(
        timeout_seconds=configuration.solver_timeout_seconds,
        threads=configuration.solver_threads,
        seed=configuration.random_seed,
        **opts,
    )


def build_problem(institution, academic_period, configuration) -> ProblemInput:
    assignments = list(
        TeachingAssignment.objects.filter(
            institution=institution,
            academic_period=academic_period,
            is_active=True,
            subject__is_active=True,
            academic_group__is_active=True,
        ).select_related("subject", "academic_group")
    )
    teacher_ids = {a.teacher_id for a in assignments}
    teachers = Teacher.objects.filter(institution=institution, is_active=True, pk__in=teacher_ids)
    blocks: dict = {}
    for av in TeacherAvailability.objects.filter(institution=institution, is_active=True, teacher_id__in=teacher_ids):
        blocks.setdefault(av.teacher_id, []).append(
            AvailabilityBlock(
                weekday=av.weekday,
                start=av.start_time,
                end=av.end_time,
                available=av.availability_type == AvailabilityType.AVAILABLE,
            )
        )
    return ProblemInput(
        teachers=tuple(
            TeacherData(
                id=str(t.pk),
                label=t.full_name,
                availability=tuple(blocks.get(t.pk, ())),
                max_hours_per_day=t.max_hours_per_day,
                max_hours_per_week=t.max_hours_per_week,
            )
            for t in teachers
        ),
        classrooms=tuple(
            ClassroomData(id=str(c.pk), building=c.building, code=c.code, label=str(c))
            for c in Classroom.objects.filter(institution=institution, is_active=True)
        ),
        assignments=tuple(
            AssignmentData(
                id=str(a.pk),
                teacher_id=str(a.teacher_id),
                subject_id=str(a.subject_id),
                subject_label=a.subject.name,
                group_id=str(a.academic_group_id),
                group_label=a.academic_group.code,
                educational_program=a.academic_group.educational_program,
                shift=a.academic_group.shift,
                required_hours=a.required_hours,
                session_duration=a.subject.session_duration,
                classroom_id=str(a.classroom_id) if a.classroom_id else None,
            )
            for a in assignments
        ),
        config=build_config(configuration),
        time_slots=tuple(
            TimeSlotData(weekday=s.weekday, start=s.start_time, end=s.end_time)
            for s in TimeSlot.objects.filter(institution=institution, is_active=True)
        ),
    )
