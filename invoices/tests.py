from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase

from accounts.models import User
from catalog.models import Product, StockMovement
from catalog.services import adjust_stock
from clients.models import Client
from invoices.models import Invoice
from invoices.services import (
    InvoiceError,
    cancel_document,
    compute_status,
    compute_totals,
    convert_quotation,
    duplicate_document,
    issue_invoice,
    line_from_product,
    save_document,
)

D = Decimal


class TotalsTests(SimpleTestCase):
    def test_vat_and_courier(self):
        totals = compute_totals(
            [(2, "3200", "15"), (1, "6500", "15")], courier_charge="60"
        )
        self.assertEqual(totals.subtotal, D("12900.00"))
        self.assertEqual(totals.vat_amount, D("1935.00"))
        self.assertEqual(totals.grand_total, D("14895.00"))

    def test_percent_discount_is_allocated_before_vat(self):
        totals = compute_totals(
            [(1, "1000", "15"), (1, "2000", "0")],
            discount_type=Invoice.DiscountType.PERCENT,
            discount_value="10",
        )
        self.assertEqual(totals.discount_amount, D("300.00"))
        self.assertEqual(totals.lines[0].discount, D("100.00"))
        self.assertEqual(totals.lines[1].discount, D("200.00"))
        self.assertEqual(totals.vat_amount, D("135.00"))
        self.assertEqual(totals.grand_total, D("2835.00"))

    def test_vat_can_be_switched_off(self):
        totals = compute_totals([(1, "5000", "15")], vat_enabled=False)
        self.assertEqual(totals.vat_amount, D("0.00"))
        self.assertEqual(totals.grand_total, D("5000.00"))

    def test_ait_is_deducted_from_payable_total(self):
        totals = compute_totals([(1, "10000", "15")], ait_rate="5")
        self.assertEqual(totals.vat_amount, D("1500.00"))
        self.assertEqual(totals.ait_amount, D("500.00"))
        self.assertEqual(totals.gross_total, D("11500.00"))
        self.assertEqual(totals.grand_total, D("11000.00"))

    def test_discount_cannot_exceed_subtotal(self):
        totals = compute_totals(
            [(1, "3000", "0")],
            discount_type=Invoice.DiscountType.AMOUNT,
            discount_value="5000",
        )
        self.assertEqual(totals.discount_amount, D("3000.00"))
        self.assertEqual(totals.grand_total, D("0.00"))


class StatusTests(SimpleTestCase):
    def _invoice(self, paid, due=date(2026, 1, 10)):
        return SimpleNamespace(
            status=Invoice.Status.SENT,
            grand_total=D("1000"),
            amount_paid=D(paid),
            due_date=due,
        )

    def test_overdue_when_unpaid_after_due_date(self):
        status = compute_status(self._invoice("0"), today=date(2026, 1, 11))
        self.assertEqual(status, Invoice.Status.OVERDUE)

    def test_partial_and_paid(self):
        today = date(2026, 1, 5)
        self.assertEqual(
            compute_status(self._invoice("400"), today=today),
            Invoice.Status.PARTIALLY_PAID,
        )
        self.assertEqual(
            compute_status(self._invoice("1000"), today=today), Invoice.Status.PAID
        )
        self.assertEqual(
            compute_status(self._invoice("0"), today=today), Invoice.Status.SENT
        )

    def test_draft_and_cancelled_never_change(self):
        draft = SimpleNamespace(
            status=Invoice.Status.DRAFT,
            grand_total=D("1000"),
            amount_paid=D("0"),
            due_date=date(2020, 1, 1),
        )
        self.assertEqual(compute_status(draft), Invoice.Status.DRAFT)


class DocumentLifecycleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="tester", password="x", role=User.Role.ADMIN
        )
        cls.client_obj = Client.objects.create(
            name="Tanvir Ahmed", phone="01711000101", address="Mohammadpur, Dhaka"
        )
        cls.product = Product.objects.create(
            name="VXE R1 Pro",
            brand="VXE",
            category=Product.Category.MOUSE,
            unit_price=D("3200"),
            default_vat_rate=D("15"),
        )
        adjust_stock(cls.product, 5, StockMovement.Reason.OPENING)

    def build(self, quantity=2, doc_type=Invoice.DocType.INVOICE, **extra):
        extra.setdefault("vat_enabled", False)
        document = Invoice(doc_type=doc_type, client=self.client_obj, **extra)
        return save_document(
            document, [line_from_product(self.product, quantity)], user=self.user
        )

    def test_numbering_is_sequential_per_type(self):
        first = self.build()
        second = self.build()
        quote = self.build(doc_type=Invoice.DocType.QUOTATION)
        self.assertRegex(first.number, r"^DTB-\d{4}-0001$")
        self.assertRegex(second.number, r"^DTB-\d{4}-0002$")
        self.assertRegex(quote.number, r"^QTN-\d{4}-0001$")

    def test_issue_and_cancel_move_stock(self):
        invoice = issue_invoice(self.build(2), user=self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 3)
        self.assertEqual(invoice.status, Invoice.Status.SENT)
        cancel_document(invoice, "Customer changed their mind", user=self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)

    def test_cannot_issue_more_than_stock(self):
        with self.assertRaises(InvoiceError):
            issue_invoice(self.build(9), user=self.user)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock_quantity, 5)

    def test_issued_invoice_is_locked_for_editing(self):
        invoice = issue_invoice(self.build(1), user=self.user)
        invoice.notes = "Edited"
        with self.assertRaises(InvoiceError):
            save_document(
                invoice, [line_from_product(self.product, 1)], user=self.user
            )

    def test_quotation_converts_once(self):
        quote = self.build(1, doc_type=Invoice.DocType.QUOTATION, vat_enabled=True)
        invoice = convert_quotation(quote, user=self.user)
        self.assertEqual(invoice.source_quotation_id, quote.pk)
        self.assertEqual(invoice.grand_total, quote.grand_total)
        self.assertEqual(invoice.grand_total, D("3680.00"))
        self.assertEqual(invoice.status, Invoice.Status.DRAFT)
        with self.assertRaises(InvoiceError):
            convert_quotation(quote, user=self.user)

    def test_duplicate_clears_serial_numbers(self):
        document = Invoice(
            doc_type=Invoice.DocType.INVOICE, client=self.client_obj, vat_enabled=False
        )
        line = line_from_product(self.product, 1)
        line["serial_number"] = "SN-0001"
        original = save_document(document, [line], user=self.user)
        copy = duplicate_document(original, user=self.user)
        self.assertNotEqual(copy.number, original.number)
        self.assertEqual(copy.status, Invoice.Status.DRAFT)
        self.assertEqual(copy.items.first().serial_number, "")

    def test_corporate_vat_invoice_needs_bin(self):
        corporate = Client.objects.create(
            name="Pixel Arena Gaming Cafe",
            customer_type=Client.CustomerType.CORPORATE,
            phone="01711000109",
            address="Uttara, Dhaka",
        )
        document = Invoice(
            doc_type=Invoice.DocType.INVOICE, client=corporate, vat_enabled=True
        )
        invoice = save_document(
            document, [line_from_product(self.product, 1)], user=self.user
        )
        with self.assertRaises(InvoiceError):
            issue_invoice(invoice, user=self.user)
