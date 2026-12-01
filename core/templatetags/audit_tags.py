from django import template

register = template.Library()

MAX_LENGTH = 140


def _text(value):
    if value is None or value == "":
        return "-"
    text = str(value)
    if len(text) <= MAX_LENGTH:
        return text
    return text[: MAX_LENGTH - 3] + "..."


@register.filter
def audit_rows(changes):
    if not isinstance(changes, dict):
        return []
    rows = []
    for field, value in changes.items():
        label = str(field).replace("_", " ").capitalize()
        if isinstance(value, dict) and value and set(value) <= {"old", "new"}:
            rows.append(
                {
                    "field": label,
                    "has_old": "old" in value,
                    "old": _text(value.get("old")),
                    "new": _text(value.get("new")),
                }
            )
        else:
            rows.append(
                {"field": label, "has_old": False, "old": "", "new": _text(value)}
            )
    return rows
