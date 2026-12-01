from decimal import ROUND_HALF_UP, Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone

from core.models import TimeStampedModel

WARRANTY_PRESETS = (
    "7 Days Replacement",
    "3 Months Seller Warranty",
    "6 Months Seller Warranty",
    "1 Year Seller Warranty",
    "1 Year Brand Warranty",
    "2 Years Brand Warranty",
    "3 Years Brand Warranty",
    "No Warranty",
)

SKU_PREFIXES = {
    "mouse": "MS",
    "keyboard": "KB",
    "audio": "AU",
    "controller": "CT",
    "monitor": "MN",
    "accessory": "AC",
}

validate_sku = RegexValidator(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*$",
    "SKU may contain letters, digits, dots, hyphens and underscores only.",
)


class ProductQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def low_stock(self):
        return self.filter(
            is_active=True,
            track_stock=True,
            stock_quantity__lte=F("low_stock_threshold"),
        )

    def out_of_stock(self):
        return self.filter(track_stock=True, stock_quantity__lte=0)

    def search(self, term):
        term = (term or "").strip()
        if not term:
            return self
        return self.filter(
            Q(name__icontains=term)
            | Q(sku__icontains=term)
            | Q(brand__icontains=term)
        )


class Product(TimeStampedModel):
    class Category(models.TextChoices):
        MOUSE = "mouse", "Mouse"
        KEYBOARD = "keyboard", "Keyboard"
        AUDIO = "audio", "Audio / IEM"
        CONTROLLER = "controller", "Controller"
        MONITOR = "monitor", "Monitor"
        ACCESSORY = "accessory", "Accessory"

    sku = models.CharField(
        "SKU",
        max_length=40,
        unique=True,
        blank=True,
        validators=[validate_sku],
        help_text="Leave blank to generate one from the category.",
    )
    name = models.CharField(max_length=160)
    brand = models.CharField(max_length=60, db_index=True)
    category = models.CharField(
        max_length=12, choices=Category.choices, default=Category.ACCESSORY, db_index=True
    )
    description = models.TextField(blank=True)
    unit = models.CharField(max_length=20, default="pcs")

    unit_price = models.DecimalField(
        "Unit price (BDT)",
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    cost_price = models.DecimalField(
        "Cost price (BDT)",
        max_digits=12,
        decimal_places=2,
        default=0,
        validators=[MinValueValidator(0)],
    )
    default_vat_rate = models.DecimalField(
        "Default VAT %",
        max_digits=5,
        decimal_places=2,
        default=15,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    hs_code = models.CharField("HS code", max_length=20, blank=True)
    warranty_period = models.CharField(max_length=80, default="7 Days Replacement")

    track_stock = models.BooleanField(default=True)
    stock_quantity = models.IntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=3)
    allow_backorder = models.BooleanField(
        default=False,
        help_text="Allow invoicing beyond available stock (pre-orders).",
    )

    image = models.ImageField(upload_to="products/", blank=True)
    is_active = models.BooleanField(default=True, db_index=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["category", "brand"])]
        constraints = [
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="product_unit_price_non_negative"
            ),
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.sku = (self.sku or "").strip().upper()
        if not self.sku:
            self.sku = self._next_sku()
        self.name = (self.name or "").strip()
        self.brand = (self.brand or "").strip()
        super().save(*args, **kwargs)

    def _next_sku(self):
        prefix = SKU_PREFIXES.get(self.category, "PR")
        latest = (
            Product.objects.filter(sku__regex=rf"^{prefix}-[0-9]{{4}}$")
            .order_by("-sku")
            .values_list("sku", flat=True)
            .first()
        )
        number = int(latest.split("-")[1]) + 1 if latest else 1
        return f"{prefix}-{number:04d}"

    @property
    def is_out_of_stock(self):
        return self.track_stock and self.stock_quantity <= 0

    @property
    def is_low_stock(self):
        return (
            self.track_stock
            and self.stock_quantity > 0
            and self.stock_quantity <= self.low_stock_threshold
        )

    @property
    def stock_status(self):
        if not self.track_stock:
            return "untracked"
        if self.stock_quantity <= 0:
            return "out"
        if self.stock_quantity <= self.low_stock_threshold:
            return "low"
        return "in"

    @property
    def margin(self):
        return self.unit_price - self.cost_price

    @property
    def margin_percent(self):
        if not self.unit_price:
            return Decimal("0.00")
        return (self.margin / self.unit_price * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    @property
    def price_incl_vat(self):
        factor = 1 + self.default_vat_rate / Decimal(100)
        return (self.unit_price * factor).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )


class StockMovement(models.Model):
    class Reason(models.TextChoices):
        OPENING = "opening", "Opening stock"
        PURCHASE = "purchase", "Stock received"
        SALE = "sale", "Sold on invoice"
        SALE_REVERSAL = "sale_reversal", "Invoice cancelled"
        RETURN = "return", "Customer return"
        RMA = "rma", "RMA / warranty"
        DAMAGE = "damage", "Damaged or lost"
        ADJUSTMENT = "adjustment", "Manual adjustment"

    product = models.ForeignKey(
        Product, on_delete=models.CASCADE, related_name="movements"
    )
    quantity_change = models.IntegerField()
    balance_after = models.IntegerField()
    reason = models.CharField(max_length=14, choices=Reason.choices, db_index=True)
    reference = models.CharField(max_length=60, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        sign = "+" if self.quantity_change > 0 else ""
        return f"{self.product.sku} {sign}{self.quantity_change}"
