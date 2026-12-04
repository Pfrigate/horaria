from django.urls import path

from apps.licensing import views

urlpatterns = [
    path("current/", views.CurrentLicenseView.as_view(), name="license-current"),
    path("usage/", views.LicenseUsageView.as_view(), name="license-usage"),
    path("plans/", views.LicensePlanListView.as_view(), name="license-plans"),
    path("status/", views.LicenseStatusView.as_view(), name="license-status"),
]
