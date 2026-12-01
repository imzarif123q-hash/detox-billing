from functools import wraps

from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied

from accounts.models import User

ALL_ROLES = (User.Role.ADMIN, User.Role.ACCOUNTANT, User.Role.STAFF)
FINANCE_ROLES = (User.Role.ADMIN, User.Role.ACCOUNTANT)
ADMIN_ROLES = (User.Role.ADMIN,)


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    allowed_roles = ALL_ROLES

    def test_func(self):
        user = self.request.user
        return user.is_active and (
            user.is_superuser or user.role in self.allowed_roles
        )


class StaffRequiredMixin(RoleRequiredMixin):
    allowed_roles = ALL_ROLES


class FinanceRequiredMixin(RoleRequiredMixin):
    allowed_roles = FINANCE_ROLES


class AdminRequiredMixin(RoleRequiredMixin):
    allowed_roles = ADMIN_ROLES


def role_required(*roles):
    allowed = roles or ALL_ROLES

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapper(request, *args, **kwargs):
            user = request.user
            if user.is_superuser or user.role in allowed:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied

        return wrapper

    return decorator


staff_required = role_required(*ALL_ROLES)
finance_required = role_required(*FINANCE_ROLES)
admin_required = role_required(*ADMIN_ROLES)
