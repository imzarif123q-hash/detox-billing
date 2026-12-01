from core.models import CompanySettings
from core.utils import accent_palette


def company(request):
    company_settings = CompanySettings.load()
    return {
        "company": company_settings,
        "brand": accent_palette(company_settings.accent_color),
    }
