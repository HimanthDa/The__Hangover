"""Context processors for site-wide template variables."""

from django.conf import settings


def site_settings(request):
    """Expose the configurable minimum age and payment mode to templates."""
    return {
        'minimum_age': getattr(settings, 'MINIMUM_AGE', 20),
        'demo_mode': getattr(settings, 'PAYMENTS_MODE', 'demo').lower() == 'demo',
    }
