from core import audit
from core.utils import client_ip


class AuditContextMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        audit.set_context(getattr(request, "user", None), client_ip(request))
        try:
            return self.get_response(request)
        finally:
            audit.clear_context()
