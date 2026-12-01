from decimal import Decimal

from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from catalog.models import Product, StockMovement

ZERO = Decimal("0.00")
_MONEY = DecimalField(max_digits=18, decimal_places=2)


class InsufficientStockError(Exception):
    def __init__(self, product, requested, available):
        self.product = product
        self.requested = requested
        self.available = available
        super().__init__(
            f"Only {available} unit(s) of {product.name} in stock; {requested} requested."
        )


@transaction.atomic
def adjust_stock(
    product,
    quantity_change,
    reason,
    *,
    reference="",
    note="",
    user=None,
    allow_negative=None,
):
    if quantity_change == 0:
        raise ValueError("Stock adjustment cannot be zero.")

    locked = Product.objects.select_for_update().get(pk=product.pk)
    if not locked.track_stock:
        return None

    new_balance = locked.stock_quantity + quantity_change
    permitted = locked.allow_backorder if allow_negative is None else allow_negative
    if quantity_change < 0 and new_balance < 0 and not permitted:
        raise InsufficientStockError(locked, abs(quantity_change), locked.stock_quantity)

    Product.objects.filter(pk=locked.pk).update(
        stock_quantity=new_balance, updated_at=timezone.now()
    )
    product.stock_quantity = new_balance
    return StockMovement.objects.create(
        product=locked,
        quantity_change=quantity_change,
        balance_after=new_balance,
        reason=reason,
        reference=reference[:60],
        note=note[:255],
        created_by=user if user is not None and user.is_authenticated else None,
    )


def inventory_snapshot():
    tracked = Product.objects.filter(is_active=True, track_stock=True)
    stocked = tracked.filter(stock_quantity__gt=0)
    cost_value = ExpressionWrapper(F("stock_quantity") * F("cost_price"), output_field=_MONEY)
    retail_value = ExpressionWrapper(F("stock_quantity") * F("unit_price"), output_field=_MONEY)
    totals = stocked.aggregate(
        units=Coalesce(Sum("stock_quantity"), Value(0)),
        cost_value=Coalesce(Sum(cost_value), Value(ZERO), output_field=_MONEY),
        retail_value=Coalesce(Sum(retail_value), Value(ZERO), output_field=_MONEY),
    )
    totals["product_count"] = Product.objects.filter(is_active=True).count()
    totals["low_count"] = Product.objects.low_stock().filter(stock_quantity__gt=0).count()
    totals["out_count"] = tracked.filter(stock_quantity__lte=0).count()
    return totals


def low_stock_products(limit=8):
    return Product.objects.low_stock().order_by("stock_quantity", "name")[:limit]
