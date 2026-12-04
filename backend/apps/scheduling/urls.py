from rest_framework.routers import DefaultRouter

from apps.scheduling import views

router = DefaultRouter()
router.register("scheduling/configurations", views.SchedulingConfigurationViewSet, basename="scheduling-configuration")
router.register("scheduling/generations", views.ScheduleGenerationViewSet, basename="scheduling-generation")
router.register("schedules", views.ScheduleViewSet, basename="schedule")
urlpatterns = router.urls
