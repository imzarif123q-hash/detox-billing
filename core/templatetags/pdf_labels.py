from django import template
from django.utils.html import format_html

register = template.Library()

LABELS = {
    "invoice": ("Invoice", "ইনভয়েস"),
    "quotation": ("Quotation", "কোটেশন"),
    "bill_to": ("Bill to", "প্রাপক"),
    "invoice_no": ("Invoice no.", "ইনভয়েস নং"),
    "quotation_no": ("Quotation no.", "কোটেশন নং"),
    "issue_date": ("Date", "তারিখ"),
    "due_date": ("Due date", "পরিশোধের শেষ তারিখ"),
    "valid_until": ("Valid until", "মেয়াদ"),
    "status": ("Status", "অবস্থা"),
    "phone": ("Phone", "ফোন"),
    "email": ("Email", "ইমেইল"),
    "bin": ("BIN", "বিআইএন"),
    "tin": ("TIN", "টিআইএন"),
    "delivery": ("Delivery", "ডেলিভারি"),
    "courier": ("Courier", "কুরিয়ার"),
    "zone": ("Zone", "জোন"),
    "service": ("Service", "সার্ভিস"),
    "consignment": ("Consignment ID", "কনসাইনমেন্ট আইডি"),
    "cod": ("Cash on delivery", "ক্যাশ অন ডেলিভারি"),
    "cod_collect": ("Amount to collect on delivery", "ডেলিভারির সময় আদায়যোগ্য"),
    "sl": ("SL", "ক্রম"),
    "description": ("Description", "বিবরণ"),
    "warranty": ("Warranty", "ওয়ারেন্টি"),
    "qty": ("Qty", "সংখ্যা"),
    "unit_price": ("Unit price", "একক মূল্য"),
    "vat_pct": ("VAT %", "ভ্যাট %"),
    "amount": ("Amount", "মোট"),
    "serial": ("Serial", "সিরিয়াল"),
    "subtotal": ("Subtotal", "উপমোট"),
    "discount": ("Discount", "ছাড়"),
    "taxable": ("Taxable value", "করযোগ্য মূল্য"),
    "vat": ("VAT", "ভ্যাট"),
    "courier_charge": ("Courier charge", "কুরিয়ার চার্জ"),
    "ait": ("AIT deducted", "এআইটি কর্তন"),
    "grand_total": ("Grand total", "সর্বমোট"),
    "paid": ("Paid", "পরিশোধিত"),
    "balance_due": ("Balance due", "বকেয়া"),
    "total_items": ("Total quantity", "মোট সংখ্যা"),
    "words": ("Amount in words", "কথায়"),
    "vat_summary": ("VAT summary", "ভ্যাট সারসংক্ষেপ"),
    "rate": ("Rate", "হার"),
    "taxable_short": ("Taxable", "করযোগ্য"),
    "how_to_pay": ("How to pay", "পরিশোধের নিয়ম"),
    "pay_ref": (
        "Use the invoice number as reference and send the TrxID on WhatsApp.",
        "রেফারেন্স হিসেবে ইনভয়েস নম্বর দিন এবং হোয়াটসঅ্যাপে TrxID পাঠান।",
    ),
    "pay_contact": (
        "Contact us on WhatsApp to arrange payment.",
        "পরিশোধের জন্য হোয়াটসঅ্যাপে যোগাযোগ করুন।",
    ),
    "bank_transfer": ("Bank transfer", "ব্যাংক ট্রান্সফার"),
    "bank_name": ("Bank", "ব্যাংক"),
    "acc_name": ("Account name", "অ্যাকাউন্টের নাম"),
    "acc_no": ("Account no.", "অ্যাকাউন্ট নম্বর"),
    "branch": ("Branch", "শাখা"),
    "routing": ("Routing no.", "রাউটিং নম্বর"),
    "notes": ("Notes", "মন্তব্য"),
    "terms": ("Warranty and return terms", "ওয়ারেন্টি ও রিটার্ন শর্তাবলি"),
    "rma": ("RMA support hours", "আরএমএ সাপোর্টের সময়"),
    "whatsapp": ("WhatsApp support", "হোয়াটসঅ্যাপ সাপোর্ট"),
    "received_by": ("Received by", "গ্রহণকারী"),
    "authorized": ("Authorized signature", "অনুমোদিত স্বাক্ষর"),
    "scan": ("Scan to verify", "যাচাই করতে স্ক্যান করুন"),
    "generated": ("Computer-generated document", "কম্পিউটারে তৈরি ডকুমেন্ট"),
    "thanks": ("Thank you for your order.", "আপনার অর্ডারের জন্য ধন্যবাদ।"),
    "quote_note": (
        "Prices and stock are confirmed at the time of order.",
        "অর্ডারের সময় মূল্য ও স্টক নিশ্চিত করা হবে।",
    ),
}


@register.simple_tag(takes_context=True)
def tr(context, key):
    english, bangla = LABELS.get(key, (key, key))
    if context.get("bn_only"):
        return format_html('<span class="bn">{}</span>', bangla)
    if context.get("show_bn"):
        return format_html('{} <span class="bn">{}</span>', english, bangla)
    return english
