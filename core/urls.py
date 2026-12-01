from django.urls import path

from core import views

app_name = "core"

urlpatterns = [
    path("settings/", views.CompanySettingsView.as_view(), name="company-settings"),
    path("audit-log/", views.AuditLogListView.as_view(), name="audit-log"),
    path("healthz/", views.healthz, name="healthz"),
]
