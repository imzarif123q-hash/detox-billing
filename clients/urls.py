from django.urls import path

from clients import views

app_name = "clients"

urlpatterns = [
    path("", views.ClientListView.as_view(), name="list"),
    path("new/", views.ClientCreateView.as_view(), name="create"),
    path("search/", views.ClientSearchView.as_view(), name="search"),
    path("<int:pk>/", views.ClientDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.ClientUpdateView.as_view(), name="update"),
    path("<int:pk>/delete/", views.ClientDeleteView.as_view(), name="delete"),
    path("<int:pk>/toggle/", views.ClientToggleActiveView.as_view(), name="toggle"),
    path("<int:pk>/ledger/", views.ClientLedgerView.as_view(), name="ledger"),
    path("<int:pk>/lookup/", views.ClientLookupView.as_view(), name="lookup"),
]
