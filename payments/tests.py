from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from catalog.models import Product, StockMovement
from catalog.services import adjust_stock
from clients.models import Client
from invoices.models import Invoice
from invoices.services import (
    InvoiceError,
    cancel_document,
    issue_invoice,
    line_from_product,
    save_document,
)
from payments.models import Payment
from payments.services import (
    PaymentError,
    delete_payment,
    record_payment,
    update_payment,
)

D = Decimal


class PaymentFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="tester", password="x", role=User.Role.ADMIN
        )
        client = Client.objects.create(
            name="Nusrat Jahan", phone="01811000102", address="Dhanmondi, Dhaka"
        )
        product = Product.objects.create(
            name="VXE R1 Pro",
            brand="VXE",
            category=Product.Category.MOUSE,
            unit_price=D("3200"),
        )
        adjust_stock(product, 10, StockMovement.Reason.OPENING)
        draft = save_document(
            Invoice(
                doc_type=Invoice.DocType.INVOICE, client=client, vat_enabled=False
            ),
            [line_from_product(product, 2)],
            user=self.user,
        )
        self.invoice = issue_invoice(draft, user=self.user)

    def pay(self, amount, trx, method=Payment.Method.BKASH):
        return record_payment(
            self.invoice,
            amount=amount,
            method=method,
            transaction_id=trx,
            user=self.user,
        )

    def test_partial_then_full_payment_updates_status(self):
        self.assertEqual(self.invoice.grand_total, D("6400.00"))
        self.pay(2000, "8n7a6d5ee1")
        self.assertEqual(self.invoice.status, Invoice.Status.PARTIALLY_PAID)
        self.assertEqual(self.invoice.amount_paid, D("2000.00"))
        self.pay(4400, "9K2L3M4N5P")
        self.assertEqual(self.invoice.status, Invoice.Status.PAID)
        self.assertEqual(self.invoice.balance_due, D("0.00"))

    def test_transaction_id_is_normalised(self):
        payment = self.pay(1000, " 8n7a 6d5ee1 ")
        self.assertEqual(payment.transaction_id, "8N7A6D5EE1")

    def test_overpayment_is_rejected(self):
        with self.assertRaises(PaymentError):
            self.pay(6401, "AAAA111122")

    def test_trxid_required_for_wallets_but_not_cash(self):
        with self.assertRaises(PaymentError):
            self.pay(1000, "")
        payment = self.pay(1000, "", method=Payment.Method.CASH_COD)
        self.assertEqual(payment.transaction_id, "")

    def test_duplicate_trxid_is_rejected(self):
        self.pay(1000, "DUP0000001")
        with self.assertRaises(PaymentError):
            self.pay(1000, "DUP0000001")
        self.assertEqual(Payment.objects.count(), 1)

    def test_deleting_payment_reverts_status(self):
        payment = self.pay(6400, "PAID000001")
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PAID)
        invoice = delete_payment(payment, user=self.user)
        self.assertEqual(invoice.status, Invoice.Status.SENT)
        self.assertEqual(invoice.amount_paid, D("0.00"))

    def test_update_payment_recalculates(self):
        payment = self.pay(6400, "EDIT000001")
        update_payment(
            payment,
            amount=D("3000"),
            method=Payment.Method.BKASH,
            payment_date=payment.payment_date,
            transaction_id="EDIT000001",
            user=self.user,
        )
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, Invoice.Status.PARTIALLY_PAID)
        self.assertEqual(self.invoice.amount_paid, D("3000.00"))

    def test_cannot_cancel_invoice_with_payments(self):
        self.pay(1000, "CANCEL0001")
        with self.assertRaises(InvoiceError):
            cancel_document(self.invoice, "Mistake", user=self.user)
