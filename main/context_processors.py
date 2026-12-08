"""Context processors for site-wide template variables."""

from django.conf import settings


def site_settings(request):
    """Expose the configurable minimum age and payment mode to templates."""
    canonical_host = getattr(
        settings, 'CANONICAL_HOST',
        'https://the-hangover-ne58.vercel.app').rstrip('/')
    return {
        'minimum_age': getattr(settings, 'MINIMUM_AGE', 20),
        'demo_mode': getattr(settings, 'PAYMENTS_MODE', 'demo').lower() == 'demo',
        # The public site address, used for canonical URLs and social
        # previews. Override with the CANONICAL_HOST env var.
        'canonical_host': canonical_host,
        # The canonical URL of this page (no query string, so filtered
        # and sorted list views canonicalise to the plain list). Views
        # can override it in their context, e.g. for paginated pages.
        'canonical_url': canonical_host + request.path,
        # Default social-preview image: the hero sketches.
        'default_og_image': canonical_host + '/static/images/hero-sketches.webp',
        # Default meta description. Views override it for their page.
        # It must always be present: the og:description tag falls back
        # to it through the `default` filter, and a filter argument
        # that names a missing variable raises VariableDoesNotExist.
        'meta_description': (
            'The Hangover is a curated beverage marketplace — 53 soft '
            'drinks, cold drinks, teas, coffees and wines in one place.'),
    }
