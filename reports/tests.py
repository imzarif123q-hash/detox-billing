from datetime import date, timedelta
from decimal import Decimal

from django.test import SimpleTestCase, TestCase
from django.utils import timezone

from accounts.models import User
from catalog.models import Product, StockMovement
from catalog.services import adjust_stock
from clients.models import Client
from invoices.models import Invoice
from invoices.services import issue_invoice, line_from_product, save_document
from reports.models import ReminderLog
from reports.reminders import pending_reminders
from reports.services import (
    add_months,
    aging_report,
    bucket_for,
    dashboard_data,
    preset_range,
    sales_report,
    vat_report,
)

D = Decimal


class HelperTests(SimpleTestCase):
    def test_aging_buckets(self):
        self.assertEqual(bucket_for(-5), "current")
        self.assertEqual(bucket_for(0), "current")
        self.assertEqual(bucket_for(1), "d1_30")
        self.assertEqual(bucket_for(30), "d1_30")
        self.assertEqual(bucket_for(31), "d31_60")
        self.assertEqual(bucket_for(61), "d61_90")
        self.assertEqual(bucket_for(91), "d90_plus")

    def test_add_months_rolls_over_years(self):
        self.assertEqual(add_months(date(2026, 1, 20), -2), date(2025, 11, 1))
        self.assertEqual(add_months(date(2026, 11, 5), 3), date(2027, 2, 1))

    def test_fiscal_year_runs_july_to_june(self):
        self.assertEqual(
            preset_range("fiscal_year", date(2026, 3, 10))[0], date(2025, 7, 1)
        )
        self.assertEqual(
            preset_range("fiscal_year", date(2026, 8, 10))[0], date(2026, 7, 1)
        )
        self.assertEqual(
            preset_range("last_month", date(2026, 3, 10)),
            (date(2026, 2, 1), date(2026, 2, 28)),
        )


class ReportDataTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="tester", password="x", role=User.Role.ADMIN
        )
        cls.client_obj = Client.objects.create(
            name="Pixel Arena Gaming Cafe",
            customer_type=Client.CustomerType.CORPORATE,
            phone="01711000109",
            email="accounts@pixelarena.example.com",
            address="Uttara, Dhaka",
            bin_number="1002345678901",
        )
        cls.product = Product.objects.create(
            name="VXE R1 Pro",
            brand="VXE",
            category=Product.Category.MOUSE,
            unit_price=D("3200"),
        )
        adjust_stock(cls.product, 10, StockMovement.Reason.OPENING)
        cls.today = timezone.localdate()
        draft = save_document(
            Invoice(
                doc_type=Invoice.DocType.INVOICE,
                client=cls.client_obj,
                vat_enabled=False,
                issue_date=cls.today - timedelta(days=20),
                due_date=cls.today - timedelta(days=10),
            ),
            [line_from_product(cls.product, 1)],
            user=cls.user,
        )
        cls.invoice = issue_invoice(draft, user=cls.user)

    def test_overdue_invoice_is_issued_as_overdue(self):
        self.assertEqual(self.invoice.status, Invoice.Status.OVERDUE)

    def test_dashboard_kpis(self):
        data = dashboard_data(self.today, finance=True)
        self.assertEqual(data["kpis"]["overdue"]["count"], 1)
        self.assertEqual(data["kpis"]["overdue"]["balance"], D("3200.00"))
        self.assertEqual(data["kpis"]["total_revenue"], D("3200.00"))
        self.assertEqual(len(data["chart"]["labels"]), 12)
        self.assertEqual(len(data["chart"]["billed"]), 12)

    def test_dashboard_hides_finance_for_staff(self):
        data = dashboard_data(self.today, finance=False)
        self.assertNotIn("kpis", data)
        self.assertNotIn("chart", data)

    def test_aging_places_invoice_in_bucket(self):
        report = aging_report(self.today)
        self.assertEqual(report["totals"]["d1_30"], D("3200.00"))
        self.assertEqual(report["grand_total"], D("3200.00"))
        self.assertEqual(report["past_due_total"], D("3200.00"))
        self.assertEqual(report["clients"][0]["cells"][1], D("3200.00"))

    def test_sales_report_totals(self):
        report = sales_report(self.today - timedelta(days=30), self.today)
        self.assertEqual(report["totals"]["count"], 1)
        self.assertEqual(report["totals"]["total"], D("3200.00"))
        self.assertEqual(report["totals"]["balance"], D("3200.00"))
        self.assertEqual(report["by_type"][0]["label"], "Corporate / B2B")
        self.assertEqual(report["by_category"][0]["label"], "Mouse")

    def test_sales_report_excludes_other_customer_type(self):
        report = sales_report(
            self.today - timedelta(days=30),
            self.today,
            customer_type=Client.CustomerType.RETAIL,
        )
        self.assertEqual(report["totals"]["count"], 0)

    def test_vat_report_with_vat_switched_off(self):
        report = vat_report(self.today - timedelta(days=30), self.today)
        self.assertEqual(report["totals"]["vat"], D("0.00"))
        self.assertEqual(report["by_rate"][0]["rate"], D("0"))
        self.assertEqual(report["by_rate"][0]["taxable"], D("3200.00"))

    def test_reminder_stage_and_no_repeat(self):
        stages = [1, 7, 14]
        pending = pending_reminders(self.today, stages)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].threshold, 7)
        self.assertEqual(pending[0].days_overdue, 10)
        self.assertFalse(pending[0].is_final)

        ReminderLog.objects.create(
            invoice=self.invoice,
            threshold_days=7,
            days_overdue=10,
            balance_due=D("3200.00"),
            to_email="accounts@pixelarena.example.com",
        )
        self.assertEqual(pending_reminders(self.today, stages), [])

        later = pending_reminders(self.today + timedelta(days=5), stages)
        self.assertEqual(len(later), 1)
        self.assertEqual(later[0].threshold, 14)
        self.assertTrue(later[0].is_final)
