import smtplib
from decimal import Decimal

from django.contrib import messages
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Count, Sum
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import DetailView, FormView, ListView, TemplateView

from accounts.permissions import FinanceRequiredMixin, StaffRequiredMixin
from catalog.models import Product
from clients.models import Client
from clients.services import client_summary, courier_rates_for
from core import audit
from core.mixins import HtmxPartialMixin, ListContextMixin, parse_date_param
from core.models import AuditLog, CompanySettings
from core.utils import taka_to_words, to_decimal
from invoices.documents import (
    PdfRenderError,
    default_email_message,
    default_email_subject,
    render_pdf,
    resolve_language,
    send_document_email,
)
from invoices.forms import (
    CancelDocumentForm,
    DocumentForm,
    DocumentItemForm,
    DocumentItemFormSet,
    EmailDocumentForm,
    TrackingForm,
    items_initial,
)
from invoices.models import Invoice
from invoices.services import (
    InvoiceError,
    cancel_document,
    compute_totals,
    convert_quotation,
    courier_charge_for,
    default_due_date,
    delete_draft,
    document_warnings,
    duplicate_document,
    issue_invoice,
    mark_overdue,
    mark_quotation_sent,
    vat_breakdown,
    verification_url,
)

ZERO = Decimal("0.00")
Status = Invoice.Status
DocType = Invoice.DocType
TRUE_VALUES = {"on", "true", "True", "1", "yes"}
MAX_LINES = 200
OVERDUE_SYNC_KEY = "invoices:overdue-sync"

SORTS = {
    "newest": ("-issue_date", "-id"),
    "oldest": ("issue_date", "id"),
    "highest": ("-grand_total", "-id"),
    "lowest": ("grand_total", "id"),
    "due": ("due_date", "id"),
}


def sync_overdue():
    if cache.add(OVERDUE_SYNC_KEY, 1, 600):
        mark_overdue()


def _int_param(value, default=0, minimum=0, maximum=MAX_LINES):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(number, maximum))


def _safe_decimal(value, default=ZERO, maximum=Decimal("999999999")):
    number = to_decimal(value, default)
    if not number.is_finite():
        return default
    return min(max(number, ZERO), maximum)


def product_initial(product, quantity=1):
    return {
        "product": product.pk,
        "description": product.name,
        "sku": product.sku,
        "unit": product.unit,
        "quantity": quantity,
        "unit_price": product.unit_price,
        "vat_rate": product.default_vat_rate,
        "warranty": product.warranty_period,
    }


def client_panel_context(client):
    company = CompanySettings.load()
    return {
        "client": client,
        "summary": client_summary(client),
        "rates": courier_rates_for(client, company),
        "zone": client.delivery_zone,
        "due_days": client.effective_due_days(company.default_due_days),
        "valid_days": company.quote_validity_days,
        "vat_default": client.is_corporate,
        "needs_bin": client.is_corporate and not client.bin_number,
    }


class DocumentListView(
    StaffRequiredMixin, HtmxPartialMixin, ListContextMixin, ListView
):
    doc_type = DocType.INVOICE
    template_name = "invoices/document_list.html"
    partial_template_name = "invoices/_document_rows.html"
    context_object_name = "documents"
    paginate_by = 25

    def get_queryset(self):
        sync_overdue()
        params = self.request.GET
        today = timezone.localdate()
        queryset = (
            Invoice.objects.filter(doc_type=self.doc_type)
            .select_related("client")
            .search(params.get("q"))
        )

        status = params.get("status", "")
        if status in Status.values:
            queryset = queryset.filter(status=status)
        elif status == "unpaid":
            queryset = queryset.receivable()
        elif status == "cod_pending":
            queryset = queryset.receivable().filter(is_cod=True)
        elif status == "expired" and self.doc_type == DocType.QUOTATION:
            queryset = queryset.filter(
                valid_until__lt=today,
                converted_at__isnull=True,
                status__in=[Status.DRAFT, Status.SENT],
            )
        elif status == "converted":
            queryset = queryset.filter(converted_at__isnull=False)

        client = params.get("client", "")
        if client.isdigit():
            queryset = queryset.filter(client_id=int(client))
        if params.get("cod") == "1":
            queryset = queryset.filter(is_cod=True)

        date_from = parse_date_param(params.get("from"))
        date_to = parse_date_param(params.get("to"))
        if date_from:
            queryset = queryset.filter(issue_date__gte=date_from)
        if date_to:
            queryset = queryset.filter(issue_date__lte=date_to)

        return queryset.order_by(*SORTS.get(params.get("sort"), SORTS["newest"]))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        billable = self.object_list.exclude(status__in=[Status.DRAFT, Status.CANCELLED])
        aggregate = billable.aggregate(
            count=Count("id"), total=Sum("grand_total"), paid=Sum("amount_paid")
        )
        total = aggregate["total"] or ZERO
        paid = aggregate["paid"] or ZERO
        context["totals"] = {
            "count": aggregate["count"],
            "total": total,
            "paid": paid,
            "balance": total - paid,
        }
        context["doc_type"] = self.doc_type
        context["is_quotation"] = self.doc_type == DocType.QUOTATION
        context["statuses"] = Status.choices
        if not self.request.htmx:
            context["status_counts"] = dict(
                Invoice.objects.filter(doc_type=self.doc_type)
                .order_by()
                .values_list("status")
                .annotate(n=Count("id"))
            )
        return context


class DocumentDetailView(StaffRequiredMixin, DetailView):
    model = Invoice
    template_name = "invoices/document_detail.html"
    context_object_name = "document"

    def get_queryset(self):
        return Invoice.objects.select_related("client", "source_quotation", "created_by")

    def get_object(self, queryset=None):
        sync_overdue()
        return super().get_object(queryset)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        document = self.object
        user = self.request.user
        items = list(document.items.select_related("product"))
        try:
            converted_invoice = document.converted_invoice
        except ObjectDoesNotExist:
            converted_invoice = None

        context.update(
            {
                "items": items,
                "vat_rows": vat_breakdown(document, items),
                "payments": (
                    document.payments.select_related("recorded_by")
                    if document.is_invoice
                    else []
                ),
                "warnings": (
                    document_warnings(document)
                    if document.is_editable or document.status == Status.DRAFT
                    else []
                ),
                "tracking_form": (
                    TrackingForm(instance=document)
                    if document.is_invoice and document.status != Status.CANCELLED
                    else None
                ),
                "converted_invoice": converted_invoice,
                "verification_url": verification_url(document),
                "print_languages": Invoice.PrintLanguage.choices,
                "can_finance": user.can_manage_finance,
                "email_ready": not (
                    document.status == Status.CANCELLED
                    or (document.is_invoice and document.status == Status.DRAFT)
                ),
            }
        )
        if user.can_manage_finance:
            context["history"] = AuditLog.objects.filter(
                model_label="invoices.Invoice", object_id=str(document.pk)
            ).select_related("user")[:15]
        return context


class DocumentBuilderView(StaffRequiredMixin, TemplateView):
    template_name = "invoices/document_form.html"
    doc_type = DocType.INVOICE
    document = None

    def get_initial(self):
        return None

    def get_items_initial(self):
        return None

    def get_form(self, data=None):
        return DocumentForm(
            data,
            instance=self.document,
            initial=self.get_initial(),
            doc_type=self.doc_type,
        )

    def get_formset(self, data=None):
        return DocumentItemFormSet(
            data, initial=self.get_items_initial() if data is None else None
        )

    def selected_client(self, form):
        try:
            return Client.objects.filter(pk=int(form["client"].value())).first()
        except (TypeError, ValueError):
            return None

    def render_forms(self, form, formset, status=200):
        client = self.selected_client(form)
        is_quotation = form.doc_type == DocType.QUOTATION
        context = self.get_context_data(
            form=form,
            formset=formset,
            document=self.document,
            doc_type=form.doc_type,
            is_quotation=is_quotation,
            client_panel=client_panel_context(client) if client else None,
            page_title=(
                f"Edit {self.document.number}"
                if self.document
                else ("New quotation" if is_quotation else "New invoice")
            ),
            company_vat_rate=str(CompanySettings.load().default_vat_rate),
            builder_config={
                "calculateUrl": reverse("invoices:calculate"),
                "lineRowUrl": reverse("invoices:line-row"),
                "clientPanelUrl": reverse("invoices:client-panel"),
                "courierRateUrl": reverse("invoices:courier-rate"),
                "productSearchUrl": reverse("catalog:product-search"),
                "isQuotation": is_quotation,
            },
        )
        return self.render_to_response(context, status=status)

    def get(self, request, *args, **kwargs):
        return self.render_forms(self.get_form(), self.get_formset())

    def post(self, request, *args, **kwargs):
        form = self.get_form(request.POST)
        formset = self.get_formset(request.POST)
        form_ok = form.is_valid()
        formset_ok = formset.is_valid()
        if form_ok and formset_ok:
            try:
                document = save_document_from_forms(request.user, form, formset)
            except InvoiceError as exc:
                form.add_error(None, str(exc))
            else:
                return self.after_save(request, document)
        return self.render_forms(form, formset)

    def after_save(self, request, document):
        action = request.POST.get("action")
        try:
            if action == "issue" and document.is_invoice:
                issue_invoice(document, user=request.user)
                messages.success(request, f"{document.number} saved and issued.")
            elif action == "send" and document.is_quotation:
                mark_quotation_sent(document, user=request.user)
                messages.success(request, f"{document.number} saved and marked as sent.")
            else:
                messages.success(request, f"{document.doc_label} {document.number} saved.")
        except InvoiceError as exc:
            messages.error(request, f"{document.number} was saved as a draft but: {exc}")
        return redirect(document)


def save_document_from_forms(user, form, formset):
    from invoices.services import save_document

    return save_document(form.instance, formset.get_items_data(), user=user)


class DocumentCreateView(DocumentBuilderView):
    def requested_client(self):
        value = self.request.GET.get("client", "")
        if value.isdigit():
            return Client.objects.filter(pk=int(value), is_active=True).first()
        return None

    def get_initial(self):
        company = CompanySettings.load()
        initial = {
            "ait_rate": company.default_ait_rate,
            "courier_name": company.courier_name,
            "courier_zone": Client.Zone.INSIDE,
            "courier_service": Invoice.CourierService.STANDARD,
            "courier_charge": ZERO,
            "discount_value": ZERO,
            "terms": company.warranty_terms,
        }
        client = self.requested_client()
        if client:
            initial.update(
                client=client.pk,
                courier_zone=client.delivery_zone,
                courier_charge=courier_charge_for(
                    client.delivery_zone, Invoice.CourierService.STANDARD, company
                ),
                vat_enabled=client.is_corporate,
            )
            if self.doc_type == DocType.INVOICE:
                initial["due_date"] = default_due_date(client)
        return initial

    def get_items_initial(self):
        value = self.request.GET.get("product", "")
        if value.isdigit():
            product = Product.objects.active().filter(pk=int(value)).first()
            if product:
                return [product_initial(product)]
        return None


class DocumentUpdateView(DocumentBuilderView):
    def prepare(self):
        self.document = get_object_or_404(
            Invoice.objects.select_related("client"), pk=self.kwargs["pk"]
        )
        self.doc_type = self.document.doc_type
        if not self.document.is_editable:
            messages.error(
                self.request,
                f"{self.document.number} can no longer be edited. "
                "Duplicate it to make a corrected copy.",
            )
            return redirect(self.document)
        return None

    def get_items_initial(self):
        return items_initial(self.document)

    def get(self, request, *args, **kwargs):
        blocked = self.prepare()
        return blocked or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        blocked = self.prepare()
        return blocked or super().post(request, *args, **kwargs)


class LineRowView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request):
        index = _int_param(request.GET.get("index"))
        product = None
        initial = None
        value = request.GET.get("product", "")
        if value.isdigit():
            product = Product.objects.active().filter(pk=int(value)).first()
            if product:
                initial = product_initial(product)
        prefix = f"form-{index}"
        return render(
            request,
            "invoices/_line_row.html",
            {
                "form": DocumentItemForm(prefix=prefix, initial=initial),
                "index": index,
                "delete_name": f"{prefix}-DELETE",
                "product": product,
            },
        )


class CalculateView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request):
        data = request.POST
        total_forms = _int_param(data.get("form-TOTAL_FORMS"))
        indexes, lines = [], []
        for index in range(total_forms):
            prefix = f"form-{index}-"
            if data.get(prefix + "DELETE") in TRUE_VALUES:
                continue
            quantity = int(
                _safe_decimal(data.get(prefix + "quantity"), maximum=Decimal("1000000"))
            )
            price = _safe_decimal(data.get(prefix + "unit_price"))
            rate = _safe_decimal(data.get(prefix + "vat_rate"), maximum=Decimal("100"))
            indexes.append(index)
            lines.append((quantity, price, rate))

        discount_type = data.get("discount_type")
        if discount_type not in Invoice.DiscountType.values:
            discount_type = Invoice.DiscountType.AMOUNT
        vat_enabled = data.get("vat_enabled") in TRUE_VALUES

        totals = compute_totals(
            lines,
            discount_type=discount_type,
            discount_value=_safe_decimal(data.get("discount_value")),
            vat_enabled=vat_enabled,
            courier_charge=_safe_decimal(data.get("courier_charge")),
            ait_rate=_safe_decimal(data.get("ait_rate"), maximum=Decimal("100")),
        )
        return render(
            request,
            "invoices/_totals.html",
            {
                "totals": totals,
                "line_amounts": [
                    {"index": index, "amounts": amounts}
                    for index, amounts in zip(indexes, totals.lines)
                ],
                "vat_enabled": vat_enabled,
                "ait_rate": _safe_decimal(data.get("ait_rate"), maximum=Decimal("100")),
                "amount_words": taka_to_words(totals.grand_total),
                "line_count": len(lines),
            },
        )


class ClientPanelView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request):
        value = request.GET.get("client", "")
        client = (
            Client.objects.filter(pk=int(value), is_active=True).first()
            if value.isdigit()
            else None
        )
        context = client_panel_context(client) if client else {"client": None}
        return render(request, "invoices/_client_panel.html", context)


class CourierRateView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request):
        zone = request.GET.get("zone")
        service = request.GET.get("service")
        if zone not in Client.Zone.values or service not in Invoice.CourierService.values:
            return JsonResponse({"error": "Invalid zone or service."}, status=400)
        return JsonResponse({"charge": str(courier_charge_for(zone, service))})


class DocumentActionView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def perform(self, request, document):
        raise NotImplementedError

    def post(self, request, pk):
        document = get_object_or_404(Invoice.objects.select_related("client"), pk=pk)
        try:
            target = self.perform(request, document)
        except InvoiceError as exc:
            messages.error(request, str(exc))
            target = None
        return redirect(target or document.get_absolute_url())


class IssueInvoiceView(DocumentActionView):
    def perform(self, request, document):
        invoice = issue_invoice(document, user=request.user)
        messages.success(request, f"{invoice.number} issued.")


class SendQuotationView(DocumentActionView):
    def perform(self, request, document):
        quotation = mark_quotation_sent(document, user=request.user)
        messages.success(request, f"{quotation.number} marked as sent.")


class DuplicateDocumentView(DocumentActionView):
    def perform(self, request, document):
        target = request.POST.get("as")
        copy = duplicate_document(
            document,
            user=request.user,
            doc_type=target if target in DocType.values else None,
        )
        messages.success(
            request,
            f"{copy.doc_label} {copy.number} created as a draft copy of {document.number}.",
        )
        return reverse("invoices:update", kwargs={"pk": copy.pk})


class DeleteDraftView(DocumentActionView):
    def perform(self, request, document):
        doc_type = document.doc_type
        number = delete_draft(document, user=request.user)
        messages.success(request, f"Draft {number} deleted.")
        return reverse(
            "invoices:list" if doc_type == DocType.INVOICE else "invoices:quotation-list"
        )


class ConvertQuotationView(FinanceRequiredMixin, DocumentActionView):
    def perform(self, request, document):
        invoice = convert_quotation(document, user=request.user)
        messages.success(
            request,
            f"{document.number} converted to invoice {invoice.number}. "
            "Review it and issue it when ready.",
        )
        return invoice.get_absolute_url()


class CancelDocumentView(FinanceRequiredMixin, FormView):
    form_class = CancelDocumentForm
    template_name = "invoices/document_cancel.html"

    @cached_property
    def document(self):
        return get_object_or_404(
            Invoice.objects.select_related("client"), pk=self.kwargs["pk"]
        )

    def get(self, request, *args, **kwargs):
        if not self.document.can_cancel:
            messages.error(request, f"{self.document.number} cannot be cancelled.")
            return redirect(self.document)
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["document"] = self.document
        return context

    def form_valid(self, form):
        try:
            cancel_document(
                self.document, form.cleaned_data["reason"], user=self.request.user
            )
        except InvoiceError as exc:
            form.add_error(None, str(exc))
            return self.form_invalid(form)
        messages.success(self.request, f"{self.document.number} cancelled.")
        return redirect(self.document)


class TrackingUpdateView(StaffRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        invoice = get_object_or_404(Invoice.objects.invoices(), pk=pk)
        if invoice.status == Status.CANCELLED:
            messages.error(request, "A cancelled invoice cannot be updated.")
            return redirect(invoice)
        form = TrackingForm(request.POST, instance=invoice)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.save(
                update_fields=["courier_name", "courier_tracking_id", "updated_at"]
            )
            messages.success(request, "Courier details saved.")
        else:
            messages.error(request, "Courier details could not be saved.")
        return redirect(invoice)


class DocumentPdfView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, pk):
        document = get_object_or_404(Invoice.objects.select_related("client"), pk=pk)
        lang = resolve_language(document, request.GET.get("lang"))
        try:
            pdf = render_pdf(document, lang=lang, request=request)
        except PdfRenderError as exc:
            messages.error(request, str(exc))
            return redirect(document)

        download = request.GET.get("download") == "1"
        if download:
            audit.record(
                AuditLog.Action.EXPORT, document, message=f"PDF downloaded ({lang})"
            )
        response = HttpResponse(pdf, content_type="application/pdf")
        disposition = "attachment" if download else "inline"
        response["Content-Disposition"] = f'{disposition}; filename="{document.number}.pdf"'
        return response


class DocumentEmailView(StaffRequiredMixin, FormView):
    form_class = EmailDocumentForm
    template_name = "invoices/document_email.html"

    @cached_property
    def document(self):
        return get_object_or_404(
            Invoice.objects.select_related("client"), pk=self.kwargs["pk"]
        )

    def guard(self):
        document = self.document
        if document.status == Status.CANCELLED:
            reason = "A cancelled document cannot be emailed."
        elif document.is_invoice and document.status == Status.DRAFT:
            reason = "Issue the invoice before emailing it."
        else:
            return None
        messages.error(self.request, reason)
        return redirect(document)

    def get(self, request, *args, **kwargs):
        return self.guard() or super().get(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        return self.guard() or super().post(request, *args, **kwargs)

    def get_initial(self):
        document = self.document
        return {
            "to_email": document.bill_email or document.client.email,
            "subject": default_email_subject(document),
            "message": default_email_message(document),
            "attach_pdf": True,
        }

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["document"] = self.document
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        document = self.document
        try:
            send_document_email(
                document,
                to_email=data["to_email"],
                subject=data["subject"],
                message=data["message"],
                attach_pdf=data["attach_pdf"],
                request=self.request,
            )
        except (PdfRenderError, smtplib.SMTPException, OSError) as exc:
            form.add_error(None, f"The email could not be sent: {exc}")
            return self.form_invalid(form)

        audit.record(
            AuditLog.Action.EMAIL, document, message=f"Emailed to {data['to_email']}"
        )
        if document.is_quotation and document.status == Status.DRAFT:
            mark_quotation_sent(document, user=self.request.user)
        messages.success(self.request, f"{document.number} emailed to {data['to_email']}.")
        return redirect(document)


class VerifyDocumentView(TemplateView):
    template_name = "invoices/verify.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        document = get_object_or_404(Invoice, public_token=self.kwargs["token"])
        context["document"] = document
        context["company"] = CompanySettings.load()
        context["is_valid_document"] = document.status not in (
            Status.DRAFT,
            Status.CANCELLED,
        )
        return context

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response
