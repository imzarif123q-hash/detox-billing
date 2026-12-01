import threading
from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID

from django.db.models.signals import post_delete, post_save, pre_save

_state = threading.local()

EXCLUDED_FIELDS = {"password", "last_login", "created_at", "updated_at"}


def set_context(user=None, ip=None):
    _state.user = user
    _state.ip = ip


def clear_context():
    _state.user = None
    _state.ip = None


def _current_user():
    user = getattr(_state, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    return None


def _serialize(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    return str(value)


def snapshot(instance):
    return {
        field.name: _serialize(getattr(instance, field.attname))
        for field in instance._meta.concrete_fields
        if field.name not in EXCLUDED_FIELDS
    }


def diff(before, after):
    return {
        name: {"old": before.get(name), "new": value}
        for name, value in after.items()
        if before.get(name) != value
    }


def record(action, instance=None, *, message="", changes=None, user=None, ip=None):
    from core.models import AuditLog

    actor = user if user is not None else _current_user()
    entry = AuditLog(
        action=action,
        message=message[:255],
        changes=changes or {},
        ip_address=ip if ip is not None else getattr(_state, "ip", None),
    )
    if actor is not None:
        entry.user_id = actor.pk
        entry.username = actor.get_username()
    if instance is not None:
        entry.model_label = instance._meta.label
        entry.object_id = str(instance.pk) if instance.pk is not None else ""
        entry.object_repr = str(instance)[:255]
    entry.save()
    return entry


def _pre_save(sender, instance, raw=False, **kwargs):
    if raw:
        return
    instance._audit_before = None
    if instance.pk is not None:
        previous = sender._default_manager.filter(pk=instance.pk).first()
        if previous is not None:
            instance._audit_before = snapshot(previous)


def _post_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    from core.models import AuditLog

    after = snapshot(instance)
    before = getattr(instance, "_audit_before", None)
    if created or before is None:
        record(
            AuditLog.Action.CREATE,
            instance,
            changes={k: {"new": v} for k, v in after.items() if v not in (None, "")},
        )
    else:
        changes = diff(before, after)
        if changes:
            record(AuditLog.Action.UPDATE, instance, changes=changes)
    instance._audit_before = None


def _post_delete(sender, instance, **kwargs):
    from core.models import AuditLog

    record(AuditLog.Action.DELETE, instance, changes=snapshot(instance))


def register(*models):
    for model in models:
        label = model._meta.label_lower
        pre_save.connect(_pre_save, sender=model, dispatch_uid=f"audit-pre-{label}")
        post_save.connect(_post_save, sender=model, dispatch_uid=f"audit-save-{label}")
        post_delete.connect(
            _post_delete, sender=model, dispatch_uid=f"audit-delete-{label}"
        )
