from django.urls import path

from payments import views

app_name = "payments"

urlpatterns = [
    path("", views.PaymentListView.as_view(), name="list"),
    path(
        "invoice/<int:invoice_pk>/new/",
        views.PaymentCreateView.as_view(),
        name="create",
    ),
    path("<int:pk>/edit/", views.PaymentUpdateView.as_view(), name="update"),
    path("<int:pk>/delete/", views.PaymentDeleteView.as_view(), name="delete"),
]
