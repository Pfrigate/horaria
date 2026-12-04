from rest_framework.routers import DefaultRouter

from apps.availability import views

router = DefaultRouter()
router.register("teacher-availability", views.TeacherAvailabilityViewSet, basename="teacher-availability")
urlpatterns = router.urls
