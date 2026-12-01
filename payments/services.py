from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import DecimalField, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.utils import format_bdt, quantize_money
from invoices.models import Invoice
from invoices.services import sync_payment_state
from payments.models import Payment

ZERO = Decimal("0.00")
_MONEY = DecimalField(max_digits=18, decimal_places=2)

DUPLICATE_MESSAGE = "A payment with this method and transaction ID is already recorded."


class PaymentError(Exception):
    pass


def _paid_total(invoice_pk, exclude_pk=None):
    queryset = Payment.objects.filter(invoice_id=invoice_pk)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.aggregate(
        total=Coalesce(Sum("amount"), Value(ZERO), output_field=_MONEY)
    )["total"]


def _normalise_trx(value):
    return "".join((value or "").split()).upper()


def _validate(method, amount, transaction_id):
    if method not in Payment.Method.values:
        raise PaymentError("Choose a valid payment method.")
    if amount <= 0:
        raise PaymentError("The payment amount must be greater than zero.")
    if method in Payment.TRXID_METHODS and not transaction_id:
        label = Payment.Method(method).label
        raise PaymentError(f"A transaction ID is required for {label} payments.")


def _sync_caller(invoice, locked):
    invoice.amount_paid = locked.amount_paid
    invoice.status = locked.status
    return invoice


def refresh_invoice_payments(invoice, *, user=None, today=None):
    return sync_payment_state(
        invoice, _paid_total(invoice.pk), user=user, today=today
    )


@transaction.atomic
def record_payment(
    invoice,
    *,
    amount,
    method,
    payment_date=None,
    transaction_id="",
    paid_from="",
    note="",
    user=None,
):
    locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if not locked.can_receive_payment:
        raise PaymentError(
            f"{locked.number} cannot receive payments while it is "
            f"{locked.get_status_display().lower()}."
        )

    amount = quantize_money(amount)
    transaction_id = _normalise_trx(transaction_id)
    _validate(method, amount, transaction_id)

    balance = locked.grand_total - _paid_total(locked.pk)
    if amount > balance:
        raise PaymentError(
            f"The payment exceeds the balance due of {format_bdt(balance)}."
        )

    try:
        with transaction.atomic():
            payment = Payment.objects.create(
                invoice=locked,
                amount=amount,
                method=method,
                payment_date=payment_date or timezone.localdate(),
                transaction_id=transaction_id,
                paid_from=paid_from,
                note=note,
                recorded_by=user if getattr(user, "is_authenticated", False) else None,
            )
    except IntegrityError as exc:
        raise PaymentError(DUPLICATE_MESSAGE) from exc

    refresh_invoice_payments(locked, user=user)
    _sync_caller(invoice, locked)
    return payment


@transaction.atomic
def update_payment(
    payment,
    *,
    amount,
    method,
    payment_date,
    transaction_id="",
    paid_from="",
    note="",
    user=None,
):
    locked = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
    amount = quantize_money(amount)
    transaction_id = _normalise_trx(transaction_id)
    _validate(method, amount, transaction_id)

    available = locked.grand_total - _paid_total(locked.pk, exclude_pk=payment.pk)
    if amount > available:
        raise PaymentError(
            f"The payment exceeds the balance due of {format_bdt(available)}."
        )

    payment.amount = amount
    payment.method = method
    payment.payment_date = payment_date
    payment.transaction_id = transaction_id
    payment.paid_from = paid_from
    payment.note = note
    try:
        with transaction.atomic():
            payment.save()
    except IntegrityError as exc:
        raise PaymentError(DUPLICATE_MESSAGE) from exc

    refresh_invoice_payments(locked, user=user)
    return payment


@transaction.atomic
def delete_payment(payment, *, user=None):
    locked = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
    payment.delete()
    refresh_invoice_payments(locked, user=user)
    return locked
