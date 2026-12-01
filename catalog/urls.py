from django.urls import path

from catalog import views

app_name = "catalog"

urlpatterns = [
    path("", views.ProductListView.as_view(), name="product-list"),
    path("products/new/", views.ProductCreateView.as_view(), name="product-create"),
    path("products/search/", views.ProductSearchView.as_view(), name="product-search"),
    path("products/<int:pk>/", views.ProductDetailView.as_view(), name="product-detail"),
    path(
        "products/<int:pk>/edit/",
        views.ProductUpdateView.as_view(),
        name="product-update",
    ),
    path(
        "products/<int:pk>/delete/",
        views.ProductDeleteView.as_view(),
        name="product-delete",
    ),
    path(
        "products/<int:pk>/toggle/",
        views.ProductToggleActiveView.as_view(),
        name="product-toggle",
    ),
    path(
        "products/<int:pk>/stock/",
        views.ProductStockAdjustView.as_view(),
        name="product-stock",
    ),
    path(
        "products/<int:pk>/lookup/",
        views.ProductLookupView.as_view(),
        name="product-lookup",
    ),
    path("stock-ledger/", views.StockMovementListView.as_view(), name="movement-list"),
]
