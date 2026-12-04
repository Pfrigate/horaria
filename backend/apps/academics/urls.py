from rest_framework.routers import DefaultRouter

from apps.academics import views

router = DefaultRouter()
router.register("periods", views.AcademicPeriodViewSet, basename="period")
router.register("groups", views.AcademicGroupViewSet, basename="group")
router.register("subjects", views.SubjectViewSet, basename="subject")
router.register("teachers", views.TeacherViewSet, basename="teacher")
router.register("classrooms", views.ClassroomViewSet, basename="classroom")
router.register("teaching-assignments", views.TeachingAssignmentViewSet, basename="teaching-assignment")
router.register("time-slots", views.TimeSlotViewSet, basename="time-slot")
urlpatterns = router.urls
