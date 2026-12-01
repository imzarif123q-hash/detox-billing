from django.contrib.auth.models import AbstractUser
from django.db import models

from core.validators import normalize_bd_phone, validate_bd_phone


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = "admin", "Admin"
        ACCOUNTANT = "accountant", "Accountant"
        STAFF = "staff", "Staff"

    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.STAFF, db_index=True
    )
    phone = models.CharField(
        max_length=20, blank=True, validators=[validate_bd_phone]
    )

    class Meta:
        ordering = ["username"]

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMIN
        if self.phone:
            self.phone = normalize_bd_phone(self.phone)
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def is_accountant_role(self):
        return self.role == self.Role.ACCOUNTANT

    @property
    def can_manage_finance(self):
        return self.role in (self.Role.ADMIN, self.Role.ACCOUNTANT)

    @property
    def can_manage_users(self):
        return self.is_admin_role
