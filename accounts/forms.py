from django import forms
from django.contrib.auth.forms import (
    AdminPasswordChangeForm,
    AuthenticationForm,
    PasswordChangeForm,
    UserCreationForm,
)

from accounts.models import User
from core.forms import StyledFormMixin


class LoginForm(StyledFormMixin, AuthenticationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"autofocus": True, "autocomplete": "username"}
        )
        self.fields["password"].widget.attrs.update(
            {"autocomplete": "current-password"}
        )


class UserCreateForm(StyledFormMixin, UserCreationForm):
    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email", "phone", "role")


class UserUpdateForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = (
            "username",
            "first_name",
            "last_name",
            "email",
            "phone",
            "role",
            "is_active",
        )

    def __init__(self, *args, acting_user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.acting_user = acting_user

    def clean(self):
        cleaned = super().clean()
        editing_self = (
            self.acting_user is not None
            and self.instance.pk == self.acting_user.pk
        )
        if editing_self:
            if cleaned.get("is_active") is False:
                raise forms.ValidationError("You cannot deactivate your own account.")
            if cleaned.get("role") and cleaned["role"] != User.Role.ADMIN:
                raise forms.ValidationError("You cannot remove your own Admin role.")
        return cleaned


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    pass


class StyledAdminPasswordForm(StyledFormMixin, AdminPasswordChangeForm):
    pass
