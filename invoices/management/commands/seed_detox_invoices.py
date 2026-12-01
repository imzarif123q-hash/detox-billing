import random
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from catalog.models import Product
from clients.models import Client
from core.utils import quantize_money
from invoices.models import Invoice
from invoices.services import (
    InvoiceError,
    cancel_document,
    convert_quotation,
    courier_charge_for,
    issue_invoice,
    line_from_product,
    mark_quotation_sent,
    save_document,
)
from payments.models import Payment
from payments.services import PaymentError, record_payment

User = get_user_model()
Method = Payment.Method
DocType = Invoice.DocType
Discount = Invoice.DiscountType
Express = Invoice.CourierService.EXPRESS

# share: "rest" pays the remaining balance, a value <= 1 is a fraction of the total,
# a value above 1 is an absolute amount in BDT. offset is days after the issue date.
DOCUMENTS = [
    {"client": "Tanvir Ahmed", "days_ago": 170,
     "items": [("MS-VXE-R1PRO", 1), ("AC-ART-HAYATE", 1)],
     "pay": [("rest", Method.BKASH, 0)]},
    {"client": "Nusrat Jahan", "days_ago": 160,
     "items": [("AU-KZ-CASTOR", 1), ("AU-MDP-DAWNPRO", 1)],
     "pay": [("rest", Method.NAGAD, 1)]},
    {"client": "Pixel Arena Gaming Cafe", "days_ago": 150,
     "items": [("MN-AOC-24G2SP", 4), ("MS-LGT-G102", 8), ("KB-RDG-K552", 8)],
     "discount": (Discount.PERCENT, 3),
     "pay": [("0.6", Method.BANK, 3), ("rest", Method.BANK, 12)]},
    {"client": "Rafiqul Islam", "days_ago": 130,
     "items": [("MS-LGT-GPXS2", 1)],
     "pay": [("rest", Method.CASH_COD, 2)]},
    {"client": "Banani Esports Lounge", "days_ago": 110,
     "items": [("MS-ATK-RS7", 4), ("KB-MCH-G75", 4)],
     "pay": [("0.5", Method.BANK, 2), ("rest", Method.BANK, 9)]},
    {"client": "Farhana Akter", "days_ago": 95,
     "items": [("CT-8BD-U2C", 1), ("AC-GAT-MYP35", 2), ("AC-DTB-COILUSBC", 1)],
     "pay": [("rest", Method.BKASH, 0)]},
    {"client": "Mahmudul Hasan", "days_ago": 80,
     "items": [("KB-KCH-K2HE", 1)], "service": Express,
     "pay": [("rest", Method.NAGAD, 2)]},
    {"client": "Rupayan Tech Solutions Ltd.", "days_ago": 70,
     "items": [("MN-MSI-G244F", 2), ("AU-MDP-CHU2", 6), ("AU-FIF-AM8", 2)],
     "ait": 5, "notes": "Purchase order PO-2026-118 attached.",
     "pay": [("rest", Method.BANK, 24)]},
    {"client": "Sadia Rahman", "days_ago": 60,
     "items": [("KB-MCH-G75", 1), ("AC-GAT-MYP35", 1)],
     "pay": [("rest", Method.BKASH, 1)]},
    {"client": "Pixel Arena Gaming Cafe", "days_ago": 45,
     "items": [("AC-GAT-MYP35", 10), ("AC-DTB-COILUSBC", 6)],
     "pay": [("0.5", Method.BANK, 6)]},
    {"client": "Tasnim Sultana", "days_ago": 38,
     "items": [("AU-MDP-CHU2", 1), ("MS-VXE-R1PRO", 1)], "cod": True, "due_days": 5,
     "pay": [("rest", Method.CASH_COD, 3)]},
    {"client": "Chattogram Gaming Hub", "days_ago": 30,
     "items": [("MS-LGT-G102", 6), ("KB-RDG-K552", 4)]},
    {"client": "Tasnim Sultana", "days_ago": 25, "state": "cancel",
     "items": [("MS-VXE-R1PRO", 1)]},
    {"client": "Imran Hossain", "days_ago": 21,
     "items": [("MS-RZR-V3HS", 1), ("MS-ATK-RS7", 1)], "service": Express,
     "pay": [("rest", Method.BKASH, 2)]},
    {"client": "Nusrat Jahan", "days_ago": 12,
     "items": [("KB-MCH-G75", 1)], "cod": True, "due_days": 14,
     "notes": "Advance received on bKash. Balance collected on delivery.",
     "pay": [("2000", Method.BKASH, 0)]},
    {"client": "Pixel Arena Gaming Cafe", "kind": "converted",
     "quote_days_ago": 20, "days_ago": 10,
     "items": [("MS-LGT-G102", 4), ("AC-DTB-COILUSBC", 2)]},
    {"client": "Rupayan Tech Solutions Ltd.", "kind": "quotation", "days_ago": 6,
     "items": [("MN-AOC-24G2SP", 10), ("MN-MSI-G244F", 5)],
     "discount": (Discount.PERCENT, 5), "valid_days": 7,
     "notes": "Pricing subject to stock at the time of order."},
    {"client": "Farhana Akter", "days_ago": 4,
     "items": [("KB-WTG-60HE", 1)], "cod": True, "due_days": 7},
    {"client": "Banani Esports Lounge", "days_ago": 2,
     "items": [("CT-XBX-WRLS", 2), ("CT-8BD-U2C", 2)]},
    {"client": "Rafiqul Islam", "days_ago": 0, "state": "draft",
     "items": [("AU-MDP-DAWNPRO", 1)]},
]


class Command(BaseCommand):
    help = (
        "Seed demo quotations, invoices and payments for Detox Tech BD. "
        "Run seed_detox_data first."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Seed even when DEBUG is False or invoices already exist.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError(
                "Refusing to seed demo data while DEBUG is False. Re-run with --force to override."
            )
        if Invoice.objects.exists() and not options["force"]:
            raise CommandError(
                "Invoices already exist. Re-run with --force to add demo documents anyway."
            )

        self.admin = User.objects.filter(role=User.Role.ADMIN).order_by("pk").first()
        self.clients = {client.name: client for client in Client.objects.all()}
        self.products = {product.sku: product for product in Product.objects.all()}
        self.rng = random.Random(2026)
        self.used_codes = set(
            Payment.objects.exclude(transaction_id="").values_list(
                "transaction_id", flat=True
            )
        )
        self._check_prerequisites()

        today = timezone.localdate()
        created = skipped = 0
        for spec in sorted(DOCUMENTS, key=lambda item: -item["days_ago"]):
            try:
                self._create(spec, today)
                created += 1
            except (InvoiceError, PaymentError) as exc:
                skipped += 1
                self.stdout.write(
                    self.style.WARNING(f"Skipped {spec['client']}: {exc}")
                )

        self.stdout.write(self.style.SUCCESS("Invoice seed complete."))
        self.stdout.write(f"  Documents created: {created}")
        if skipped:
            self.stdout.write(f"  Documents skipped: {skipped}")
        for status, label in Invoice.Status.choices:
            count = Invoice.objects.invoices().filter(status=status).count()
            self.stdout.write(f"  Invoices {label:<15}: {count}")
        self.stdout.write(
            f"  Quotations        : {Invoice.objects.quotations().count()}"
        )
        self.stdout.write(f"  Payments recorded : {Payment.objects.count()}")

    def _check_prerequisites(self):
        missing_clients = {
            spec["client"] for spec in DOCUMENTS if spec["client"] not in self.clients
        }
        missing_skus = {
            sku
            for spec in DOCUMENTS
            for sku, _ in spec["items"]
            if sku not in self.products
        }
        if missing_clients or missing_skus or self.admin is None:
            raise CommandError(
                "Demo clients, products or an admin user are missing. "
                "Run `python manage.py seed_detox_data` first."
            )

    def _trx(self, method):
        if method == Method.CASH_COD:
            return ""
        alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
        while True:
            code = "".join(self.rng.choice(alphabet) for _ in range(10))
            if code not in self.used_codes:
                self.used_codes.add(code)
                return code

    def _tracking(self):
        return "SEED-" + "".join(self.rng.choice("0123456789") for _ in range(8))

    def _create(self, spec, today):
        client = self.clients[spec["client"]]
        kind = spec.get("kind", "invoice")
        state = spec.get("state", "issued")
        is_quote = kind in ("quotation", "converted")
        age = spec["quote_days_ago"] if kind == "converted" else spec["days_ago"]
        issue_date = today - timedelta(days=age)
        service = spec.get("service", Invoice.CourierService.STANDARD)
        discount_type, discount_value = spec.get("discount", (Discount.AMOUNT, 0))

        document = Invoice(
            doc_type=DocType.QUOTATION if is_quote else DocType.INVOICE,
            client=client,
            issue_date=issue_date,
            vat_enabled=client.is_corporate,
            ait_rate=Decimal(str(spec.get("ait", 0))),
            discount_type=discount_type,
            discount_value=Decimal(str(discount_value)),
            courier_zone=client.delivery_zone,
            courier_service=service,
            courier_charge=courier_charge_for(client.delivery_zone, service),
            is_cod=spec.get("cod", False),
            notes=spec.get("notes", ""),
        )
        if is_quote:
            document.valid_until = issue_date + timedelta(
                days=spec.get("valid_days", 7)
            )
        elif "due_days" in spec:
            document.due_date = issue_date + timedelta(days=spec["due_days"])
        if kind == "invoice" and state == "issued" and spec["days_ago"] >= 2:
            document.courier_tracking_id = self._tracking()

        items = [
            line_from_product(self.products[sku], quantity)
            for sku, quantity in spec["items"]
        ]
        document = save_document(document, items, user=self.admin)

        if kind == "quotation":
            mark_quotation_sent(document, user=self.admin)
            return
        if kind == "converted":
            mark_quotation_sent(document, user=self.admin)
            document = convert_quotation(
                document,
                user=self.admin,
                issue_date=today - timedelta(days=spec["days_ago"]),
            )
        if state == "draft":
            return

        document = issue_invoice(document, user=self.admin)
        for share, method, offset in spec.get("pay", []):
            self._pay(document, client, share, method, offset, today)
        if state == "cancel":
            cancel_document(
                document, "Customer cancelled before dispatch.", user=self.admin
            )

    def _pay(self, invoice, client, share, method, offset, today):
        if share == "rest":
            amount = invoice.grand_total - invoice.amount_paid
        else:
            value = Decimal(str(share))
            amount = (
                quantize_money(invoice.grand_total * value)
                if value <= 1
                else quantize_money(value)
            )
        paid_from = (
            client.phone
            if method in (Method.BKASH, Method.NAGAD, Method.ROCKET)
            else ""
        )
        record_payment(
            invoice,
            amount=amount,
            method=method,
            payment_date=min(today, invoice.issue_date + timedelta(days=offset)),
            transaction_id=self._trx(method),
            paid_from=paid_from,
            user=self.admin,
        )
