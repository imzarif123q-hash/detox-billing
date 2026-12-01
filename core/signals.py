from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver

from core import audit
from core.models import AuditLog
from core.utils import client_ip


@receiver(user_logged_in)
def log_sign_in(sender, request, user, **kwargs):
    audit.record(
        AuditLog.Action.LOGIN,
        user,
        user=user,
        ip=client_ip(request),
        message="Signed in",
    )


@receiver(user_logged_out)
def log_sign_out(sender, request, user, **kwargs):
    if user is None:
        return
    audit.record(
        AuditLog.Action.LOGOUT,
        user,
        user=user,
        ip=client_ip(request),
        message="Signed out",
    )


@receiver(user_login_failed)
def log_failed_sign_in(sender, credentials, request=None, **kwargs):
    attempted = credentials.get("username", "")
    audit.record(
        AuditLog.Action.OTHER,
        message=f"Failed sign-in attempt for '{attempted}'",
        ip=client_ip(request) if request is not None else None,
    )
