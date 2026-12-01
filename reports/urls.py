from django.urls import path

from reports import views

app_name = "reports"

urlpatterns = [
    path("", views.ReportIndexView.as_view(), name="index"),
    path("sales/", views.SalesReportView.as_view(), name="sales"),
    path("vat/", views.VatReportView.as_view(), name="vat"),
    path("aging/", views.AgingReportView.as_view(), name="aging"),
]
