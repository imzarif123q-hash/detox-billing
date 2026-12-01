from django.urls import path

from invoices import views
from invoices.models import Invoice

app_name = "invoices"

urlpatterns = [
    path("", views.DocumentListView.as_view(), name="list"),
    path(
        "quotations/",
        views.DocumentListView.as_view(
            doc_type=Invoice.DocType.QUOTATION,
            template_name="invoices/document_list.html",
        ),
        name="quotation-list",
    ),
    path("new/", views.DocumentCreateView.as_view(), name="create"),
    path(
        "quotations/new/",
        views.DocumentCreateView.as_view(doc_type=Invoice.DocType.QUOTATION),
        name="quotation-create",
    ),
    path("builder/line-row/", views.LineRowView.as_view(), name="line-row"),
    path("builder/calculate/", views.CalculateView.as_view(), name="calculate"),
    path("builder/client-panel/", views.ClientPanelView.as_view(), name="client-panel"),
    path("builder/courier-rate/", views.CourierRateView.as_view(), name="courier-rate"),
    path(
        "verify/<uuid:token>/",
        views.VerifyDocumentView.as_view(),
        name="verify",
    ),
    path("<int:pk>/", views.DocumentDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.DocumentUpdateView.as_view(), name="update"),
    path("<int:pk>/issue/", views.IssueInvoiceView.as_view(), name="issue"),
    path("<int:pk>/send/", views.SendQuotationView.as_view(), name="send"),
    path("<int:pk>/convert/", views.ConvertQuotationView.as_view(), name="convert"),
    path("<int:pk>/cancel/", views.CancelDocumentView.as_view(), name="cancel"),
    path("<int:pk>/duplicate/", views.DuplicateDocumentView.as_view(), name="duplicate"),
    path("<int:pk>/delete/", views.DeleteDraftView.as_view(), name="delete"),
    path("<int:pk>/tracking/", views.TrackingUpdateView.as_view(), name="tracking"),
    path("<int:pk>/pdf/", views.DocumentPdfView.as_view(), name="pdf"),
    path("<int:pk>/email/", views.DocumentEmailView.as_view(), name="email"),
]
