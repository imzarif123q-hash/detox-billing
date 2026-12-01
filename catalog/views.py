from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db import transaction
from django.db.models import ProtectedError, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    FormView,
    ListView,
    UpdateView,
)

from accounts.permissions import (
    AdminRequiredMixin,
    FinanceRequiredMixin,
    StaffRequiredMixin,
)
from catalog.forms import ProductForm, StockAdjustmentForm
from catalog.models import WARRANTY_PRESETS, Product, StockMovement
from catalog.services import InsufficientStockError, adjust_stock, inventory_snapshot
from core.mixins import HtmxPartialMixin, ListContextMixin, parse_date_param

SORTS = {
    "name": "name",
    "-name": "-name",
    "price": "unit_price",
    "-price": "-unit_price",
    "stock": "stock_quantity",
    "-stock": "-stock_quantity",
    "recent": "-updated_at",
}


class ProductListView(StaffRequiredMixin, HtmxPartialMixin, ListContextMixin, ListView):
    model = Product
    template_name = "catalog/product_list.html"
    partial_template_name = "catalog/_product_rows.html"
    context_object_name = "products"
    paginate_by = 25

    def get_queryset(self):
        params = self.request.GET
        queryset = Product.objects.search(params.get("q"))

        if params.get("category") in Product.Category.values:
            queryset = queryset.filter(category=params["category"])
        if params.get("brand"):
            queryset = queryset.filter(brand__iexact=params["brand"])
        if params.get("status") == "active":
            queryset = queryset.filter(is_active=True)
        elif params.get("status") == "inactive":
            queryset = queryset.filter(is_active=False)

        stock = params.get("stock")
        if stock == "low":
            queryset = queryset.low_stock()
        elif stock == "out":
            queryset = queryset.out_of_stock()
        elif stock == "in":
            queryset = queryset.filter(Q(track_stock=False) | Q(stock_quantity__gt=0))

        return queryset.order_by(SORTS.get(params.get("sort"), "name"), "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["categories"] = Product.Category.choices
        context["brands"] = (
            Product.objects.order_by("brand")
            .values_list("brand", flat=True)
            .distinct()
        )
        context["show_cost"] = self.request.user.can_manage_finance
        if context["show_cost"] and not self.request.htmx:
            context["snapshot"] = inventory_snapshot()
        return context


class ProductDetailView(StaffRequiredMixin, DetailView):
    model = Product
    template_name = "catalog/product_detail.html"
    context_object_name = "product"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["movements"] = self.object.movements.select_related("created_by")[:25]
        context["adjust_form"] = StockAdjustmentForm()
        context["show_cost"] = self.request.user.can_manage_finance
        return context


class ProductFormContextMixin:
    page_title = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = self.page_title or f"Edit {self.object.name}"
        context["warranty_presets"] = WARRANTY_PRESETS
        context["brand_suggestions"] = (
            Product.objects.order_by("brand").values_list("brand", flat=True).distinct()
        )
        return context

    def get_success_url(self):
        return reverse("catalog:product-detail", kwargs={"pk": self.object.pk})


class ProductCreateView(
    FinanceRequiredMixin, ProductFormContextMixin, CreateView
):
    model = Product
    form_class = ProductForm
    template_name = "catalog/product_form.html"
    page_title = "New product"

    def form_valid(self, form):
        with transaction.atomic():
            response = super().form_valid(form)
            opening = form.cleaned_data.get("opening_stock") or 0
            if opening > 0 and self.object.track_stock:
                adjust_stock(
                    self.object,
                    opening,
                    StockMovement.Reason.OPENING,
                    note="Opening stock",
                    user=self.request.user,
                )
        messages.success(self.request, "Product created.")
        return response


class ProductUpdateView(
    FinanceRequiredMixin, SuccessMessageMixin, ProductFormContextMixin, UpdateView
):
    model = Product
    form_class = ProductForm
    template_name = "catalog/product_form.html"
    success_message = "Product updated."


class ProductDeleteView(AdminRequiredMixin, DeleteView):
    model = Product
    template_name = "catalog/product_confirm_delete.html"
    context_object_name = "product"
    success_url = reverse_lazy("catalog:product-list")

    def form_valid(self, form):
        product = self.object
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "This product is referenced by other records and cannot be deleted. Deactivate it instead.",
            )
            return redirect("catalog:product-detail", pk=product.pk)
        messages.success(self.request, f"Product {product.name} deleted.")
        return response


class ProductToggleActiveView(FinanceRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        product = get_object_or_404(Product, pk=pk)
        product.is_active = not product.is_active
        product.save(update_fields=["is_active", "updated_at"])
        state = "activated" if product.is_active else "deactivated"
        messages.success(request, f"{product.name} {state}.")
        return redirect("catalog:product-detail", pk=product.pk)


class ProductStockAdjustView(StaffRequiredMixin, FormView):
    form_class = StockAdjustmentForm
    template_name = "catalog/stock_adjust.html"

    @cached_property
    def product(self):
        return get_object_or_404(Product, pk=self.kwargs["pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["product"] = self.product
        return context

    def form_valid(self, form):
        try:
            movement = adjust_stock(
                self.product,
                form.cleaned_data["quantity_change"],
                form.cleaned_data["reason"],
                note=form.cleaned_data["note"],
                user=self.request.user,
            )
        except InsufficientStockError as exc:
            form.add_error("quantity_change", str(exc))
            return self.form_invalid(form)

        if movement is None:
            messages.error(
                self.request,
                "Stock tracking is turned off for this product. Enable it on the product first.",
            )
        else:
            messages.success(
                self.request,
                f"Stock updated. {self.product.name} now has {movement.balance_after} in stock.",
            )
        return redirect("catalog:product-detail", pk=self.product.pk)


class StockMovementListView(FinanceRequiredMixin, ListContextMixin, ListView):
    model = StockMovement
    template_name = "catalog/movement_list.html"
    context_object_name = "movements"
    paginate_by = 50

    def get_queryset(self):
        params = self.request.GET
        queryset = StockMovement.objects.select_related("product", "created_by")

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(product__name__icontains=search)
                | Q(product__sku__icontains=search)
                | Q(reference__icontains=search)
            )
        if params.get("reason") in StockMovement.Reason.values:
            queryset = queryset.filter(reason=params["reason"])

        date_from = parse_date_param(params.get("from"))
        date_to = parse_date_param(params.get("to"))
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["reasons"] = StockMovement.Reason.choices
        return context


class ProductSearchView(StaffRequiredMixin, ListView):
    model = Product
    template_name = "catalog/_product_options.html"
    context_object_name = "products"

    def get_queryset(self):
        params = self.request.GET
        queryset = Product.objects.active().search(params.get("q"))
        if params.get("category") in Product.Category.values:
            queryset = queryset.filter(category=params["category"])
        return queryset.order_by("name")[:10]


class ProductLookupView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, pk):
        product = get_object_or_404(Product, pk=pk, is_active=True)
        return JsonResponse(
            {
                "id": product.pk,
                "sku": product.sku,
                "name": product.name,
                "brand": product.brand,
                "category": product.category,
                "unit": product.unit,
                "unit_price": str(product.unit_price),
                "vat_rate": str(product.default_vat_rate),
                "warranty": product.warranty_period,
                "hs_code": product.hs_code,
                "track_stock": product.track_stock,
                "stock": product.stock_quantity,
                "allow_backorder": product.allow_backorder,
            }
        )
