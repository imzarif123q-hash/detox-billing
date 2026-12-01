from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag(takes_context=True)
def active_nav(context):
    request = context.get("request")
    match = getattr(request, "resolver_match", None)
    if match is None:
        return ""

    namespace = match.namespace
    name = match.url_name or ""

    if not namespace:
        return "dashboard" if name == "dashboard" else ""

    if namespace == "invoices":
        is_quotation = (
            name.startswith("quotation")
            or bool(context.get("is_quotation"))
            or bool(getattr(context.get("document"), "is_quotation", False))
        )
        return "quotations" if is_quotation else "invoices"

    if namespace == "catalog":
        return "stock" if name == "movement-list" else "catalog"

    if namespace == "core":
        return {"company-settings": "settings", "audit-log": "audit"}.get(name, "")

    if namespace == "accounts":
        if name.startswith("user"):
            return "users"
        if name in ("profile", "password-change"):
            return "profile"
        return ""

    if namespace in ("clients", "payments", "reports"):
        return namespace

    return ""


@register.filter
def aria_current(value, expected):
    return mark_safe('aria-current="page"') if value == expected else ""
