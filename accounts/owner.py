"""Shared owner check for The Hangover.

Only the account whose email matches settings.OWNER_EMAIL is the
store owner. The owner dashboard, the product-manager pages and
Django admin all use this one check, so changing the owner email
in one place (the OWNER_EMAIL setting / environment variable)
changes it everywhere. No password is involved here — sign-in
still goes through Django's normal login.
"""

from django.conf import settings


def is_owner(user):
    """True only for the store owner's account: authenticated and
    the email matches settings.OWNER_EMAIL (case-insensitive)."""
    return bool(
        user is not None
        and user.is_authenticated
        and user.email
        and user.email.strip().lower()
        == getattr(settings, 'OWNER_EMAIL', '').strip().lower())
