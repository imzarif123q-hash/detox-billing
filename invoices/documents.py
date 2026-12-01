import logging
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from core.models import CompanySettings
from core.utils import accent_palette, format_bdt
from invoices.models import Invoice
from invoices.services import qr_data_uri, vat_breakdown, verification_url

logger = logging.getLogger(__name__)


class PdfRenderError(Exception):
    pass


def logo_uri(company):
    if not company.logo:
        return ""
    try:
        path = Path(company.logo.path)
    except (ValueError, NotImplementedError):
        return ""
    return path.as_uri() if path.is_file() else ""


def resolve_language(document, lang=None):
    if lang in Invoice.PrintLanguage.values:
        return lang
    return document.print_language


def document_context(document, lang=None):
    company = CompanySettings.load()
    language = resolve_language(document, lang)
    items = list(document.items.select_related("product"))
    return {
        "document": document,
        "client": document.client,
        "items": items,
        "company": company,
        "brand": accent_palette(company.accent_color),
        "lang": language,
        "show_en": language != Invoice.PrintLanguage.BANGLA,
        "show_bn": language
        in (Invoice.PrintLanguage.BANGLA, Invoice.PrintLanguage.BILINGUAL),
        "bn_only": language == Invoice.PrintLanguage.BANGLA,
        "qr_uri": qr_data_uri(document),
        "verification_url": verification_url(document),
        "vat_rows": vat_breakdown(document, items),
        "logo_uri": logo_uri(company),
        "total_quantity": sum(item.quantity for item in items),
        "amount_words_en": document.amount_in_words,
        "amount_words_bn": document.amount_in_words_bn,
        "show_payment_block": document.is_invoice and document.balance_due > 0,
        "generated_at": timezone.now(),
    }


def render_pdf(document, *, lang=None, request=None):
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        raise PdfRenderError(
            "PDF generation is unavailable: WeasyPrint or its system libraries are not installed."
        ) from exc

    html = render_to_string(
        "pdf/document.html", document_context(document, lang), request=request
    )
    try:
        return HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf()
    except Exception as exc:
        logger.exception("PDF rendering failed for %s", document.number)
        raise PdfRenderError(
            "The PDF could not be generated. Check the server log for details."
        ) from exc


def default_email_subject(document):
    company = CompanySettings.load()
    return f"{document.doc_label} {document.number} from {company.name}"


def default_email_message(document):
    company = CompanySettings.load()
    name = document.bill_contact or document.bill_name
    total = format_bdt(document.grand_total)
    if document.is_quotation:
        valid = (
            f" It is valid until {document.valid_until.strftime('%d/%m/%Y')}."
            if document.valid_until
            else ""
        )
        body = (
            f"Please find our quotation {document.number} for {total}.{valid} "
            "Reply to this email or message us on WhatsApp to confirm your order."
        )
    else:
        due = (
            f" Payment is due by {document.due_date.strftime('%d/%m/%Y')}."
            if document.due_date and document.balance_due > 0
            else ""
        )
        body = (
            f"Please find your invoice {document.number} for {total}, "
            f"with {format_bdt(document.balance_due)} outstanding.{due}"
        )
    return (
        f"Dear {name},\n\n{body}\n\n"
        f"For any question, contact us on WhatsApp at {company.whatsapp}.\n\n"
        f"Regards,\n{company.name}"
    )


def send_document_email(
    document, *, to_email, subject, message, attach_pdf=True, lang=None, request=None
):
    company = CompanySettings.load()
    context = {
        "document": document,
        "company": company,
        "brand": accent_palette(company.accent_color),
        "message": message,
        "verification_url": verification_url(document),
    }
    mail = EmailMultiAlternatives(
        subject=subject,
        body=render_to_string("email/document_email.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to_email],
        reply_to=[company.email] if company.email else None,
    )
    mail.attach_alternative(
        render_to_string("email/document_email.html", context), "text/html"
    )
    if attach_pdf:
        mail.attach(
            f"{document.number}.pdf",
            render_pdf(document, lang=lang, request=request),
            "application/pdf",
        )
    mail.send(fail_silently=False)
