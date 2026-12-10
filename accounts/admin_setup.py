"""Admin account setup for the Vercel bootstrap (Phase 10).

The old bootstrap created the admin superuser with a hardcoded
password and — worse — RESET that password on every cold start, so
anyone who read the public repo knew the live admin password and no
password change could ever stick. That is fixed, and the admin is
now owner-only as well:

- The password comes only from the ADMIN_PASSWORD environment
  variable. If it is not set, nothing is created or changed and a
  warning is logged.
- The admin account is the store owner: the user whose email is
  settings.OWNER_EMAIL (default himanthd06@gmail.com), username
  'himanth'. If such a user already exists — for example because
  the owner signed up on the live site first — the bootstrap
  promotes them to staff + superuser and NEVER resets their
  password, so the password they chose at signup keeps working.
  If no such user exists, one is created with the ADMIN_PASSWORD
  value, so on a fresh deploy the owner logs into /admin/ with
  their email and that Vercel password.
- The legacy 'admin' / admin@thehangover.com superuser is demoted
  (staff and superuser removed) whenever the bootstrap runs with
  a password, so the old admin password cannot be used for
  anything privileged. Django admin itself also refuses any
  non-owner account (see accounts.admin_site).
"""

import logging

from django.conf import settings

logger = logging.getLogger(__name__)

ADMIN_USERNAME = 'admin'
ADMIN_EMAIL = 'admin@thehangover.com'
OWNER_USERNAME = 'himanth'


def _demote_legacy_admin(User, owner_email):
    """Remove staff/superuser from the legacy 'admin' account, if
    it exists and is not the owner. Returns True if anything
    changed."""
    legacy = User.objects.filter(username=ADMIN_USERNAME).exclude(
        email__iexact=owner_email).first()
    if legacy is None:
        return False
    if not legacy.is_staff and not legacy.is_superuser:
        return False
    legacy.is_staff = False
    legacy.is_superuser = False
    legacy.save()
    logger.info('Legacy admin account demoted.')
    return True


def ensure_admin(password):
    """Make sure the owner can log into Django admin.

    Returns True when anything was created or changed, False
    otherwise. A missing password means "do nothing": no account
    is created with a default password, and an existing account
    is never touched — including its password.
    """
    if not password:
        logger.warning(
            'ADMIN_PASSWORD is not set; the admin account was not '
            'created. Set ADMIN_PASSWORD in the environment to create it.')
        return False

    from django.contrib.auth import get_user_model
    User = get_user_model()
    owner_email = getattr(
        settings, 'OWNER_EMAIL', 'himanthd06@gmail.com').strip()

    changed = _demote_legacy_admin(User, owner_email)

    owner = User.objects.filter(email__iexact=owner_email).first()
    if owner is not None:
        if not owner.is_staff or not owner.is_superuser:
            owner.is_staff = True
            owner.is_superuser = True
            owner.save()
            changed = True
            logger.info('Owner account promoted to superuser.')
        return changed

    User.objects.create_superuser(OWNER_USERNAME, owner_email, password)
    logger.info('Owner superuser created.')
    return True
