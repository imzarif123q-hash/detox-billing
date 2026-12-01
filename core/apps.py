from django.apps import AppConfig, apps


class CoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "core"
    verbose_name = "Core"

    def ready(self):
        from core import audit, signals  # noqa: F401

        audit.register(
            self.get_model("CompanySettings"),
            apps.get_model("accounts", "User"),
        )
