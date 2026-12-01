from django.utils.cache import patch_vary_headers
from django.utils.dateparse import parse_date

from core.utils import querystring_without_page


def parse_date_param(value):
    try:
        return parse_date(value or "")
    except ValueError:
        return None


class HtmxPartialMixin:
    partial_template_name = None

    def get_template_names(self):
        htmx = getattr(self.request, "htmx", None)
        if (
            self.partial_template_name
            and htmx
            and not htmx.boosted
            and not htmx.history_restore_request
        ):
            return [self.partial_template_name]
        return super().get_template_names()

    def render_to_response(self, context, **response_kwargs):
        response = super().render_to_response(context, **response_kwargs)
        patch_vary_headers(response, ["HX-Request"])
        return response


class ListContextMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["filters"] = self.request.GET
        context["querystring"] = querystring_without_page(self.request)
        return context


class CreatedByMixin:
    def form_valid(self, form):
        instance = form.instance
        if (
            instance.pk is None
            and hasattr(instance, "created_by_id")
            and instance.created_by_id is None
        ):
            instance.created_by = self.request.user
        return super().form_valid(form)
