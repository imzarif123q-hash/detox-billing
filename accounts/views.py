from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeView
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils.functional import cached_property
from django.views import View
from django.views.generic import CreateView, FormView, ListView, UpdateView

from accounts.forms import (
    LoginForm,
    ProfileForm,
    StyledAdminPasswordForm,
    StyledPasswordChangeForm,
    UserCreateForm,
    UserUpdateForm,
)
from accounts.models import User
from accounts.permissions import AdminRequiredMixin, StaffRequiredMixin
from core import audit
from core.models import AuditLog
from core.utils import querystring_without_page


class AppLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


class UserListView(AdminRequiredMixin, ListView):
    model = User
    template_name = "accounts/user_list.html"
    context_object_name = "users"
    paginate_by = 25

    def get_queryset(self):
        params = self.request.GET
        queryset = User.objects.all()

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
                | Q(phone__icontains=search)
            )
        if params.get("role") in User.Role.values:
            queryset = queryset.filter(role=params["role"])
        if params.get("status") == "active":
            queryset = queryset.filter(is_active=True)
        elif params.get("status") == "inactive":
            queryset = queryset.filter(is_active=False)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["roles"] = User.Role.choices
        context["filters"] = self.request.GET
        context["querystring"] = querystring_without_page(self.request)
        return context


class UserCreateView(AdminRequiredMixin, SuccessMessageMixin, CreateView):
    model = User
    form_class = UserCreateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user-list")
    success_message = "User account created."

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = "New user"
        return context


class UserUpdateView(AdminRequiredMixin, SuccessMessageMixin, UpdateView):
    model = User
    form_class = UserUpdateForm
    template_name = "accounts/user_form.html"
    success_url = reverse_lazy("accounts:user-list")
    success_message = "User account updated."

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["acting_user"] = self.request.user
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"Edit {self.object.display_name}"
        return context


class UserToggleActiveView(AdminRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        target = get_object_or_404(User, pk=pk)
        if target.pk == request.user.pk:
            messages.error(request, "You cannot deactivate your own account.")
        else:
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            state = "activated" if target.is_active else "deactivated"
            messages.success(request, f"{target.display_name} {state}.")
        return redirect("accounts:user-list")


class UserSetPasswordView(AdminRequiredMixin, FormView):
    template_name = "accounts/user_set_password.html"
    form_class = StyledAdminPasswordForm
    success_url = reverse_lazy("accounts:user-list")

    @cached_property
    def target(self):
        return get_object_or_404(User, pk=self.kwargs["pk"])

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["user"] = self.target
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["target"] = self.target
        return context

    def form_valid(self, form):
        form.save()
        audit.record(
            AuditLog.Action.OTHER,
            self.target,
            message="Password reset by administrator",
        )
        messages.success(
            self.request, f"Password updated for {self.target.display_name}."
        )
        return super().form_valid(form)


class ProfileView(StaffRequiredMixin, SuccessMessageMixin, UpdateView):
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Profile updated."

    def get_object(self, queryset=None):
        return self.request.user


class AppPasswordChangeView(SuccessMessageMixin, PasswordChangeView):
    form_class = StyledPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Password changed."
