from django.contrib.messages.views import SuccessMessageMixin
from django.db import connection
from django.db.utils import Error as DatabaseError
from django.http import JsonResponse
from django.urls import reverse_lazy
from django.utils.dateparse import parse_date
from django.views.generic import ListView, UpdateView

from accounts.permissions import AdminRequiredMixin
from core.forms import CompanySettingsForm
from core.models import AuditLog, CompanySettings
from core.utils import querystring_without_page


def healthz(request):
    try:
        connection.ensure_connection()
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


class CompanySettingsView(AdminRequiredMixin, SuccessMessageMixin, UpdateView):
    form_class = CompanySettingsForm
    template_name = "core/company_settings.html"
    success_url = reverse_lazy("core:company-settings")
    success_message = "Company settings saved."

    def get_object(self, queryset=None):
        return CompanySettings.objects.get_or_create(pk=1)[0]


class AuditLogListView(AdminRequiredMixin, ListView):
    model = AuditLog
    template_name = "core/audit_log.html"
    context_object_name = "entries"
    paginate_by = 50

    @staticmethod
    def _parse_date(value):
        try:
            return parse_date(value or "")
        except ValueError:
            return None

    def get_queryset(self):
        params = self.request.GET
        queryset = AuditLog.objects.select_related("user")

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                models_q_search(search)
            )
        if params.get("action"):
            queryset = queryset.filter(action=params["action"])
        if params.get("model"):
            queryset = queryset.filter(model_label=params["model"])

        date_from = self._parse_date(params.get("from"))
        date_to = self._parse_date(params.get("to"))
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["actions"] = AuditLog.Action.choices
        context["model_labels"] = sorted(
            AuditLog.objects.exclude(model_label="")
            .order_by()
            .values_list("model_label", flat=True)
            .distinct()
        )
        context["filters"] = self.request.GET
        context["querystring"] = querystring_without_page(self.request)
        return context


def models_q_search(term):
    from django.db.models import Q

    return (
        Q(username__icontains=term)
        | Q(object_repr__icontains=term)
        | Q(message__icontains=term)
        | Q(object_id__iexact=term)
    )
