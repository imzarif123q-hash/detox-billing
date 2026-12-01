import base64
from collections import defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from catalog.models import StockMovement
from catalog.services import InsufficientStockError, adjust_stock
from clients.models import Client
from clients.services import client_summary
from core import audit
from core.models import AuditLog, CompanySettings
from core.utils import format_bdt, format_lakh, quantize_money, to_decimal
from invoices.models import DocumentSequence, Invoice, InvoiceItem

ZERO = Decimal("0.00")
HUNDRED = Decimal("100")

Status = Invoice.Status
DocType = Invoice.DocType
OPEN_STATUSES = (Status.SENT, Status.PARTIALLY_PAID, Status.OVERDUE)


class InvoiceError(Exception):
    pass


@dataclass(frozen=True)
class LineAmounts:
    line_total: Decimal
    discount: Decimal
    taxable: Decimal
    vat: Decimal


@dataclass(frozen=True)
class DocumentTotals:
    subtotal: Decimal
    discount_amount: Decimal
    taxable_amount: Decimal
    vat_amount: Decimal
    courier_charge: Decimal
    ait_amount: Decimal
    gross_total: Decimal
    grand_total: Decimal
    lines: tuple


def _actor(user):
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


def _lock(pk):
    return Invoice.objects.select_for_update().get(pk=pk)


def _money(value):
    return quantize_money(value)


def _resolve_discount(subtotal, discount_type, value):
    value = max(to_decimal(value), ZERO)
    if discount_type == Invoice.DiscountType.PERCENT:
        value = _money(subtotal * min(value, HUNDRED) / HUNDRED)
    return min(_money(value), subtotal)


def _allocate(total, weights):
    weight_sum = sum(weights, ZERO)
    if total <= 0 or weight_sum <= 0:
        return [ZERO for _ in weights]
    last = max(index for index, weight in enumerate(weights) if weight > 0)
    shares = []
    allocated = ZERO
    for index, weight in enumerate(weights):
        if weight <= 0:
            shares.append(ZERO)
            continue
        if index == last:
            share = total - allocated
        else:
            share = _money(total * weight / weight_sum)
        share = min(max(share, ZERO), weight)
        shares.append(share)
        allocated += share
    return shares


def compute_totals(
    lines,
    *,
    discount_type=Invoice.DiscountType.AMOUNT,
    discount_value=0,
    vat_enabled=True,
    courier_charge=0,
    ait_rate=0,
):
    """Pure calculation. `lines` is an iterable of (quantity, unit_price, vat_rate).

    Discount is spread across lines in proportion to line value, VAT is charged on the
    discounted value of each line, courier is outside the VAT base, and AIT is a
    deduction at source on the VAT-exclusive taxable amount.
    """
    prepared = [
        (to_decimal(quantity), to_decimal(price), to_decimal(rate))
        for quantity, price, rate in lines
    ]
    line_totals = [_money(quantity * price) for quantity, price, _ in prepared]
    subtotal = sum(line_totals, ZERO)
    discount = _resolve_discount(subtotal, discount_type, discount_value)
    shares = _allocate(discount, line_totals)

    results = []
    for (_, _, rate), total, share in zip(prepared, line_totals, shares):
        taxable = total - share
        vat = _money(taxable * rate / HUNDRED) if vat_enabled else ZERO
        results.append(LineAmounts(total, share, taxable, vat))

    discount_amount = sum((line.discount for line in results), ZERO)
    taxable_amount = subtotal - discount_amount
    vat_amount = sum((line.vat for line in results), ZERO)
    courier = max(_money(courier_charge), ZERO)
    ait_amount = _money(taxable_amount * to_decimal(ait_rate) / HUNDRED)
    gross_total = taxable_amount + vat_amount + courier
    grand_total = max(gross_total - ait_amount, ZERO)

    return DocumentTotals(
        subtotal=subtotal,
        discount_amount=discount_amount,
        taxable_amount=taxable_amount,
        vat_amount=vat_amount,
        courier_charge=courier,
        ait_amount=ait_amount,
        gross_total=gross_total,
        grand_total=grand_total,
        lines=tuple(results),
    )


def _status_for(grand_total, amount_paid, due_date, today):
    if grand_total - amount_paid <= 0:
        return Status.PAID
    if due_date and due_date < today:
        return Status.OVERDUE
    if amount_paid > 0:
        return Status.PARTIALLY_PAID
    return Status.SENT


def compute_status(invoice, today=None):
    if invoice.status in (Status.DRAFT, Status.CANCELLED):
        return invoice.status
    return _status_for(
        invoice.grand_total,
        invoice.amount_paid,
        invoice.due_date,
        today or timezone.localdate(),
    )


def _transition(invoice, status, *, message="", user=None, **fields):
    previous = invoice.status
    values = {"status": status, "updated_at": timezone.now(), **fields}
    Invoice.objects.filter(pk=invoice.pk).update(**values)
    for name, value in values.items():
        setattr(invoice, name, value)
    if previous != status:
        old_label = Invoice.Status(previous).label
        new_label = Invoice.Status(status).label
        audit.record(
            AuditLog.Action.STATUS,
            invoice,
            message=message or f"{invoice.number}: {old_label} to {new_label}",
            user=_actor(user),
            changes={"status": {"old": previous, "new": status}},
        )


def sync_payment_state(invoice, amount_paid, *, user=None, today=None):
    invoice.amount_paid = amount_paid
    status = compute_status(invoice, today)
    _transition(invoice, status, user=user, amount_paid=amount_paid)
    return invoice


def mark_overdue(today=None):
    today = today or timezone.localdate()
    ids = list(
        Invoice.objects.invoices()
        .filter(
            status__in=[Status.SENT, Status.PARTIALLY_PAID],
            due_date__lt=today,
            grand_total__gt=models_f("amount_paid"),
        )
        .values_list("pk", flat=True)
    )
    if ids:
        Invoice.objects.filter(pk__in=ids).update(
            status=Status.OVERDUE, updated_at=timezone.now()
        )
        audit.record(
            AuditLog.Action.OTHER,
            message=f"{len(ids)} invoice(s) marked overdue",
            changes={"invoice_ids": ids},
        )
    return len(ids)


def models_f(name):
    from django.db.models import F

    return F(name)


def next_document_number(doc_type, issue_date=None):
    year = (issue_date or timezone.localdate()).year
    company = CompanySettings.load()
    prefix = (
        company.invoice_prefix if doc_type == DocType.INVOICE else company.quote_prefix
    )
    with transaction.atomic():
        sequence, _ = DocumentSequence.objects.select_for_update().get_or_create(
            doc_type=doc_type, year=year
        )
        sequence.last_number += 1
        sequence.save(update_fields=["last_number"])
    return f"{prefix}-{year}-{sequence.last_number:04d}"


def default_due_date(client, issue_date=None):
    issue_date = issue_date or timezone.localdate()
    days = client.effective_due_days(CompanySettings.load().default_due_days)
    return issue_date + timedelta(days=days)


def default_valid_until(issue_date=None):
    issue_date = issue_date or timezone.localdate()
    return issue_date + timedelta(days=CompanySettings.load().quote_validity_days)


def courier_charge_for(zone, service, company=None):
    company = company or CompanySettings.load()
    inside = zone == Client.Zone.INSIDE
    if service == Invoice.CourierService.EXPRESS:
        return (
            company.courier_inside_dhaka_express
            if inside
            else company.courier_outside_dhaka_express
        )
    return (
        company.courier_inside_dhaka_standard
        if inside
        else company.courier_outside_dhaka_standard
    )


def _client_snapshot(client):
    return {
        "bill_name": client.name,
        "bill_contact": client.contact_person,
        "bill_phone": client.phone,
        "bill_email": client.email,
        "bill_address": client.address,
        "bill_bin": client.bin_number,
        "bill_tin": client.tin_number,
    }


def line_from_product(product, quantity=1, *, unit_price=None, vat_rate=None):
    return {
        "product": product,
        "sku": product.sku,
        "description": product.name,
        "unit": product.unit,
        "quantity": quantity,
        "unit_price": product.unit_price if unit_price is None else unit_price,
        "vat_rate": product.default_vat_rate if vat_rate is None else vat_rate,
        "warranty": product.warranty_period,
        "serial_number": "",
        "warranty_note": "",
    }


def _item_data(item, *, keep_serial=True):
    return {
        "product": item.product,
        "sku": item.sku,
        "description": item.description,
        "unit": item.unit,
        "quantity": item.quantity,
        "unit_price": item.unit_price,
        "vat_rate": item.vat_rate,
        "warranty": item.warranty,
        "serial_number": item.serial_number if keep_serial else "",
        "warranty_note": item.warranty_note,
    }


def _clean_line(raw, default_vat):
    product = raw.get("product")
    description = (raw.get("description") or "").strip()
    if not description and product is not None:
        description = product.name
    if not description:
        raise InvoiceError("Every line needs a description.")
    quantity = int(raw.get("quantity") or 0)
    if quantity < 1:
        raise InvoiceError(f"'{description}' needs a quantity of at least 1.")
    unit_price = _money(raw.get("unit_price"))
    if unit_price < 0:
        raise InvoiceError(f"'{description}' cannot have a negative price.")
    return {
        "product": product,
        "sku": (raw.get("sku") or (product.sku if product else "")).strip(),
        "description": description,
        "unit": (raw.get("unit") or "pcs").strip(),
        "quantity": quantity,
        "unit_price": unit_price,
        "vat_rate": to_decimal(raw.get("vat_rate"), to_decimal(default_vat)),
        "warranty": (raw.get("warranty") or "").strip(),
        "serial_number": (raw.get("serial_number") or "").strip(),
        "warranty_note": (raw.get("warranty_note") or "").strip(),
    }


def _apply_totals(invoice, totals):
    invoice.subtotal = totals.subtotal
    invoice.discount_amount = totals.discount_amount
    invoice.taxable_amount = totals.taxable_amount
    invoice.vat_amount = totals.vat_amount
    invoice.courier_charge = totals.courier_charge
    invoice.gross_total = totals.gross_total
    invoice.ait_amount = totals.ait_amount
    invoice.grand_total = totals.grand_total


@transaction.atomic
def save_document(invoice, items, *, user=None):
    company = CompanySettings.load()
    lines = [_clean_line(raw, company.default_vat_rate) for raw in items]
    if not lines:
        raise InvoiceError("Add at least one line item.")

    if invoice.pk is not None:
        current = _lock(invoice.pk)
        if not current.is_editable:
            raise InvoiceError(f"{current.number} can no longer be edited.")
    elif invoice.created_by_id is None:
        invoice.created_by = _actor(user)

    if invoice.issue_date is None:
        invoice.issue_date = timezone.localdate()
    if not invoice.number:
        invoice.number = next_document_number(invoice.doc_type, invoice.issue_date)
    if not invoice.terms:
        invoice.terms = company.warranty_terms
    if not invoice.courier_name:
        invoice.courier_name = company.courier_name

    for name, value in _client_snapshot(invoice.client).items():
        setattr(invoice, name, value)

    if invoice.is_quotation:
        invoice.due_date = None
        invoice.is_cod = False
        invoice.valid_until = invoice.valid_until or default_valid_until(
            invoice.issue_date
        )
    else:
        invoice.valid_until = None
        invoice.due_date = invoice.due_date or default_due_date(
            invoice.client, invoice.issue_date
        )

    totals = compute_totals(
        [(line["quantity"], line["unit_price"], line["vat_rate"]) for line in lines],
        discount_type=invoice.discount_type,
        discount_value=invoice.discount_value,
        vat_enabled=invoice.vat_enabled,
        courier_charge=invoice.courier_charge,
        ait_rate=invoice.ait_rate,
    )
    _apply_totals(invoice, totals)
    invoice.save()

    invoice.items.all().delete()
    InvoiceItem.objects.bulk_create(
        [
            InvoiceItem(
                invoice=invoice,
                position=index,
                product=line["product"],
                sku=line["sku"],
                description=line["description"],
                unit=line["unit"],
                quantity=line["quantity"],
                unit_price=line["unit_price"],
                vat_rate=line["vat_rate"],
                warranty=line["warranty"],
                serial_number=line["serial_number"],
                warranty_note=line["warranty_note"],
                line_total=amounts.line_total,
                taxable_value=amounts.taxable,
                vat_amount=amounts.vat,
            )
            for index, (line, amounts) in enumerate(zip(lines, totals.lines), start=1)
        ]
    )
    return invoice


def _product_quantities(items):
    quantities = defaultdict(int)
    products = {}
    for item in items:
        if item.product_id:
            quantities[item.product_id] += item.quantity
            products[item.product_id] = item.product
    return [(products[pk], quantities[pk]) for pk in sorted(quantities)]


def _deduct_stock(invoice, items, user):
    try:
        for product, quantity in _product_quantities(items):
            adjust_stock(
                product,
                -quantity,
                StockMovement.Reason.SALE,
                reference=invoice.number,
                note=f"Invoice {invoice.number}",
                user=user,
            )
    except InsufficientStockError as exc:
        raise InvoiceError(str(exc)) from exc


def _restore_stock(invoice, items, user):
    for product, quantity in _product_quantities(items):
        adjust_stock(
            product,
            quantity,
            StockMovement.Reason.SALE_REVERSAL,
            reference=invoice.number,
            note=f"Cancelled {invoice.number}",
            user=user,
        )


def _validate_for_issue(invoice, items):
    if not items:
        raise InvoiceError("Add at least one line item before issuing.")
    if invoice.grand_total <= 0:
        raise InvoiceError("The invoice total must be greater than zero.")
    client = invoice.client
    if not client.is_active:
        raise InvoiceError(
            f"{client.name} is inactive. Reactivate the client before issuing."
        )
    if (
        client.is_corporate
        and invoice.vat_enabled
        and invoice.vat_amount > 0
        and not client.bin_number
    ):
        raise InvoiceError(
            "Corporate VAT invoices need the client's BIN. Add it on the client profile first."
        )


@transaction.atomic
def issue_invoice(invoice, *, user=None):
    locked = _lock(invoice.pk)
    if not locked.is_invoice:
        raise InvoiceError("Only invoices can be issued.")
    if locked.status != Status.DRAFT:
        raise InvoiceError(f"{locked.number} has already been issued.")

    items = list(locked.items.select_related("product"))
    _validate_for_issue(locked, items)
    snapshot = _client_snapshot(locked.client)
    _deduct_stock(locked, items, user)

    status = _status_for(
        locked.grand_total, ZERO, locked.due_date, timezone.localdate()
    )
    _transition(
        locked,
        status,
        message=f"Issued {locked.number}",
        user=user,
        sent_at=timezone.now(),
        stock_deducted=True,
        **snapshot,
    )
    return locked


@transaction.atomic
def mark_quotation_sent(quotation, *, user=None):
    locked = _lock(quotation.pk)
    if not locked.is_quotation:
        raise InvoiceError("Only quotations can be marked as sent this way.")
    if locked.status != Status.DRAFT:
        return locked
    _transition(
        locked,
        Status.SENT,
        message=f"Marked {locked.number} as sent",
        user=user,
        sent_at=timezone.now(),
    )
    return locked


@transaction.atomic
def cancel_document(document, reason, *, user=None):
    reason = (reason or "").strip()
    if not reason:
        raise InvoiceError("Enter a reason for cancelling.")
    locked = _lock(document.pk)
    if locked.status == Status.CANCELLED:
        raise InvoiceError(f"{locked.number} is already cancelled.")
    if locked.converted_at is not None:
        raise InvoiceError(
            f"{locked.number} was converted to an invoice. Cancel the invoice instead."
        )
    if locked.is_invoice and locked.payments.exists():
        raise InvoiceError(
            f"{locked.number} has recorded payments. Remove them before cancelling."
        )

    if locked.stock_deducted:
        _restore_stock(locked, list(locked.items.select_related("product")), user)

    _transition(
        locked,
        Status.CANCELLED,
        message=f"Cancelled {locked.number}: {reason}"[:255],
        user=user,
        cancelled_at=timezone.now(),
        cancel_reason=reason[:255],
        stock_deducted=False,
    )
    return locked


@transaction.atomic
def delete_draft(document, *, user=None):
    locked = _lock(document.pk)
    if not locked.is_deletable:
        raise InvoiceError(
            f"{locked.number} is not a draft. Cancel it instead of deleting."
        )
    if locked.source_quotation_id:
        Invoice.objects.filter(pk=locked.source_quotation_id).update(
            converted_at=None, updated_at=timezone.now()
        )
    number = locked.number
    locked.delete()
    return number


@transaction.atomic
def convert_quotation(quotation, *, user=None, issue_date=None):
    source = _lock(quotation.pk)
    if not source.is_quotation:
        raise InvoiceError("Only quotations can be converted.")
    if source.status == Status.CANCELLED:
        raise InvoiceError(f"{source.number} is cancelled and cannot be converted.")
    if source.converted_at is not None:
        raise InvoiceError(f"{source.number} has already been converted.")

    invoice = Invoice(
        doc_type=DocType.INVOICE,
        client=source.client,
        source_quotation=source,
        issue_date=issue_date or timezone.localdate(),
        vat_enabled=source.vat_enabled,
        ait_rate=source.ait_rate,
        discount_type=source.discount_type,
        discount_value=source.discount_value,
        courier_name=source.courier_name,
        courier_zone=source.courier_zone,
        courier_service=source.courier_service,
        courier_charge=source.courier_charge,
        notes=source.notes,
        internal_notes=source.internal_notes,
        terms=source.terms,
        print_language=source.print_language,
    )
    items = [_item_data(item) for item in source.items.select_related("product")]
    invoice = save_document(invoice, items, user=user)

    now = timezone.now()
    Invoice.objects.filter(pk=source.pk).update(converted_at=now, updated_at=now)
    quotation.converted_at = now
    audit.record(
        AuditLog.Action.STATUS,
        source,
        message=f"Converted to invoice {invoice.number}",
        user=_actor(user),
    )
    return invoice


@transaction.atomic
def duplicate_document(source, *, user=None, doc_type=None):
    original = Invoice.objects.select_related("client").get(pk=source.pk)
    target_type = doc_type or original.doc_type
    copy = Invoice(
        doc_type=target_type,
        client=original.client,
        vat_enabled=original.vat_enabled,
        ait_rate=original.ait_rate,
        discount_type=original.discount_type,
        discount_value=original.discount_value,
        courier_name=original.courier_name,
        courier_zone=original.courier_zone,
        courier_service=original.courier_service,
        courier_charge=original.courier_charge,
        is_cod=original.is_cod if target_type == DocType.INVOICE else False,
        notes=original.notes,
        internal_notes=original.internal_notes,
        terms=original.terms,
        print_language=original.print_language,
    )
    items = [
        _item_data(item, keep_serial=False)
        for item in original.items.select_related("product")
    ]
    return save_document(copy, items, user=user)


def document_warnings(invoice):
    warnings = []
    company = CompanySettings.load()
    client = invoice.client
    if invoice.vat_amount > 0:
        if not company.bin_number:
            warnings.append(
                "Company BIN is not set. VAT invoices should carry the seller BIN. "
                "Add it under Company settings."
            )
        if client.is_corporate and not client.bin_number:
            warnings.append(
                f"{client.name} has no BIN. Corporate VAT invoices cannot be issued without it."
            )
    if invoice.is_invoice and invoice.status == Status.DRAFT:
        items = invoice.items.select_related("product")
        for product, quantity in _product_quantities(items):
            if (
                product.track_stock
                and not product.allow_backorder
                and quantity > product.stock_quantity
            ):
                warnings.append(
                    f"{product.name}: {quantity} on this invoice, "
                    f"{product.stock_quantity} in stock."
                )
        if client.credit_limit is not None:
            projected = client_summary(client)["outstanding"] + invoice.grand_total
            if projected > client.credit_limit:
                warnings.append(
                    f"Issuing this invoice takes {client.name} over the credit limit "
                    f"of {format_bdt(client.credit_limit)}."
                )
    return warnings


def vat_breakdown(invoice, items=None):
    rows = defaultdict(lambda: [ZERO, ZERO])
    for item in items if items is not None else invoice.items.all():
        rate = item.vat_rate if invoice.vat_enabled else ZERO
        rows[rate][0] += item.taxable_value
        rows[rate][1] += item.vat_amount
    return [
        {"rate": rate, "taxable": values[0], "vat": values[1]}
        for rate, values in sorted(rows.items())
    ]


def verification_url(invoice):
    path = reverse("invoices:verify", kwargs={"token": invoice.public_token})
    return f"{settings.SITE_URL}{path}"


def qr_payload(invoice):
    return "\n".join(
        [
            f"{invoice.doc_label} {invoice.number}",
            f"Total BDT {format_lakh(invoice.grand_total)}",
            verification_url(invoice),
        ]
    )


def qr_data_uri(invoice, box_size=6):
    import qrcode

    qr = qrcode.QRCode(
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=1,
    )
    qr.add_data(qr_payload(invoice))
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
