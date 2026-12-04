from rest_framework.routers import DefaultRouter

from apps.audit import views

router = DefaultRouter()
router.register("audit-logs", views.AuditLogViewSet, basename="audit-log")
urlpatterns = router.urls
