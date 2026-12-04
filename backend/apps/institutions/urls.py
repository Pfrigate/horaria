from rest_framework.routers import DefaultRouter

from apps.institutions import views

router = DefaultRouter()
router.register("institutions", views.InstitutionViewSet, basename="institution")
router.register("memberships", views.MembershipViewSet, basename="membership")
router.register("users", views.InstitutionUserViewSet, basename="user")
urlpatterns = router.urls
