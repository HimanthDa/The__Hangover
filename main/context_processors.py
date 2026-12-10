"""Context processors for site-wide template variables."""

from django.conf import settings


def _product_count():
    """Number of products actually for sale right now (active and
    in stock). The catalogue count shown on the site must come from
    the database, never from a hardcoded number. Returns 0 when the
    database cannot be read (for example, while migrations run)."""
    try:
        from products.models import Product
        return Product.objects.filter(
            is_active=True, in_stock=True).count()
    except Exception:
        return 0


def _is_owner(request):
    """True when the signed-in user is the store owner
    (settings.OWNER_EMAIL). Templates use it to show the owner
    Dashboard link only to the owner."""
    user = getattr(request, 'user', None)
    return bool(
        user is not None
        and user.is_authenticated
        and user.email
        and user.email.strip().lower()
        == getattr(settings, 'OWNER_EMAIL', '').strip().lower())


def site_settings(request):
    """Expose the configurable minimum age and payment mode to templates."""
    canonical_host = getattr(
        settings, 'CANONICAL_HOST',
        'https://the-hangover-ne58.vercel.app').rstrip('/')
    count = _product_count()
    return {
        'minimum_age': getattr(settings, 'MINIMUM_AGE', 20),
        # True only for the store owner; base.html shows the owner
        # Dashboard link only when this is set.
        'is_owner': _is_owner(request),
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
        # Number of products for sale, from the database. Templates
        # use it for the catalogue count instead of a hardcoded 53.
        'product_count': count,
        # Default meta description. Views override it for their page.
        # It must always be present: the og:description tag falls back
        # to it through the `default` filter, and a filter argument
        # that names a missing variable raises VariableDoesNotExist.
        'meta_description': (
            'The Hangover is a curated beverage marketplace — '
            f'{count} drink{"s" if count != 1 else ""} across soft '
            'drinks, cold drinks, teas, coffees and wines in one '
            'place.'),
    }
