import csv

from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.db.models import ProtectedError, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import (
    CreateView,
    DeleteView,
    DetailView,
    ListView,
    UpdateView,
)

from accounts.permissions import (
    AdminRequiredMixin,
    FinanceRequiredMixin,
    StaffRequiredMixin,
)
from clients.constants import DHAKA_AREAS, DISTRICTS
from clients.forms import ClientForm
from clients.models import Client
from clients.services import (
    client_ledger,
    client_summary,
    courier_rates_for,
    recent_documents,
)
from core import audit
from core.mixins import (
    CreatedByMixin,
    HtmxPartialMixin,
    ListContextMixin,
    parse_date_param,
)
from core.models import AuditLog, CompanySettings

SORTS = {
    "name": "name",
    "-name": "-name",
    "newest": "-created_at",
    "oldest": "created_at",
}


class ClientListView(StaffRequiredMixin, HtmxPartialMixin, ListContextMixin, ListView):
    model = Client
    template_name = "clients/client_list.html"
    partial_template_name = "clients/_client_rows.html"
    context_object_name = "clients"
    paginate_by = 25

    def get_queryset(self):
        params = self.request.GET
        queryset = Client.objects.all()

        search = params.get("q", "").strip()
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(phone__icontains=search)
                | Q(email__icontains=search)
                | Q(code__icontains=search)
                | Q(bin_number__icontains=search)
            )
        if params.get("type") in Client.CustomerType.values:
            queryset = queryset.filter(customer_type=params["type"])
        if params.get("zone") in Client.Zone.values:
            queryset = queryset.filter(delivery_zone=params["zone"])
        if params.get("district") in DISTRICTS:
            queryset = queryset.filter(district=params["district"])
        if params.get("status") == "active":
            queryset = queryset.filter(is_active=True)
        elif params.get("status") == "inactive":
            queryset = queryset.filter(is_active=False)

        return queryset.order_by(SORTS.get(params.get("sort"), "name"), "pk")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["customer_types"] = Client.CustomerType.choices
        context["zones"] = Client.Zone.choices
        context["districts"] = DISTRICTS
        return context


class ClientDetailView(StaffRequiredMixin, DetailView):
    model = Client
    template_name = "clients/client_detail.html"
    context_object_name = "client"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["summary"] = client_summary(self.object)
        context["recent_documents"] = recent_documents(self.object)
        return context


class ClientFormContextMixin:
    page_title = ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = self.page_title or f"Edit {self.object.name}"
        context["area_suggestions"] = DHAKA_AREAS
        return context

    def get_success_url(self):
        return reverse("clients:detail", kwargs={"pk": self.object.pk})


class ClientCreateView(
    StaffRequiredMixin,
    CreatedByMixin,
    SuccessMessageMixin,
    ClientFormContextMixin,
    CreateView,
):
    model = Client
    form_class = ClientForm
    template_name = "clients/client_form.html"
    page_title = "New client"
    success_message = "Client created."

    def get_initial(self):
        initial = super().get_initial()
        client_type = self.request.GET.get("type")
        if client_type in Client.CustomerType.values:
            initial["customer_type"] = client_type
        return initial


class ClientUpdateView(
    StaffRequiredMixin, SuccessMessageMixin, ClientFormContextMixin, UpdateView
):
    model = Client
    form_class = ClientForm
    template_name = "clients/client_form.html"
    success_message = "Client updated."


class ClientDeleteView(AdminRequiredMixin, DeleteView):
    model = Client
    template_name = "clients/client_confirm_delete.html"
    context_object_name = "client"
    success_url = reverse_lazy("clients:list")

    def form_valid(self, form):
        client = self.object
        try:
            response = super().form_valid(form)
        except ProtectedError:
            messages.error(
                self.request,
                "This client has invoices on record and cannot be deleted. Deactivate the client instead.",
            )
            return redirect("clients:detail", pk=client.pk)
        messages.success(self.request, f"Client {client.name} deleted.")
        return response


class ClientToggleActiveView(FinanceRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        client = get_object_or_404(Client, pk=pk)
        client.is_active = not client.is_active
        client.save(update_fields=["is_active", "updated_at"])
        state = "activated" if client.is_active else "deactivated"
        messages.success(request, f"{client.name} {state}.")
        return redirect("clients:detail", pk=client.pk)


class ClientLedgerView(FinanceRequiredMixin, DetailView):
    model = Client
    template_name = "clients/client_ledger.html"
    context_object_name = "client"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        date_from = parse_date_param(self.request.GET.get("from"))
        date_to = parse_date_param(self.request.GET.get("to"))
        context["date_from"] = date_from
        context["date_to"] = date_to
        context["ledger"] = client_ledger(self.object, date_from, date_to)
        context["summary"] = client_summary(self.object)
        return context

    def render_to_response(self, context, **response_kwargs):
        if self.request.GET.get("format") == "csv":
            return self._csv_response(context["ledger"])
        return super().render_to_response(context, **response_kwargs)

    def _csv_response(self, ledger):
        client = self.object
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="ledger-{client.code or client.pk}.csv"'
        )
        response.write("\ufeff")
        writer = csv.writer(response)
        writer.writerow(
            ["Date", "Type", "Reference", "Details", "Debit", "Credit", "Balance"]
        )
        writer.writerow(
            ["", "Opening", "", "Opening balance", "", "", f"{ledger['opening_balance']:.2f}"]
        )
        for row in ledger["entries"]:
            writer.writerow(
                [
                    row["date"].strftime("%d/%m/%Y"),
                    row["kind"].title(),
                    row["reference"],
                    row["details"],
                    f"{row['debit']:.2f}" if row["debit"] else "",
                    f"{row['credit']:.2f}" if row["credit"] else "",
                    f"{row['balance']:.2f}",
                ]
            )
        writer.writerow(
            [
                "",
                "Closing",
                "",
                "Closing balance",
                f"{ledger['total_debit']:.2f}",
                f"{ledger['total_credit']:.2f}",
                f"{ledger['closing_balance']:.2f}",
            ]
        )
        audit.record(
            AuditLog.Action.EXPORT, client, message="Client ledger CSV export"
        )
        return response


class ClientSearchView(StaffRequiredMixin, ListView):
    model = Client
    template_name = "clients/_client_options.html"
    context_object_name = "clients"

    def get_queryset(self):
        search = self.request.GET.get("q", "").strip()
        queryset = Client.objects.filter(is_active=True)
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(phone__icontains=search)
                | Q(contact_person__icontains=search)
                | Q(code__icontains=search)
            )
        return queryset.order_by("name")[:10]


class ClientLookupView(StaffRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, pk):
        client = get_object_or_404(Client, pk=pk, is_active=True)
        company = CompanySettings.load()
        rates = courier_rates_for(client, company)
        return JsonResponse(
            {
                "id": client.pk,
                "code": client.code,
                "name": client.name,
                "customer_type": client.customer_type,
                "contact_person": client.contact_person,
                "phone": client.phone,
                "email": client.email,
                "address": client.address,
                "area": client.area,
                "district": client.district,
                "delivery_zone": client.delivery_zone,
                "bin": client.bin_number,
                "tin": client.tin_number,
                "vat_challan_ready": client.vat_challan_ready,
                "due_days": client.effective_due_days(company.default_due_days),
                "courier_standard": str(rates["standard"]),
                "courier_express": str(rates["express"]),
            }
        )
