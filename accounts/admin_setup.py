"""Admin account setup for the Vercel bootstrap (Phase 10).

The old bootstrap created the admin superuser with a hardcoded
password and — worse — RESET that password on every cold start, so
anyone who read the public repo knew the live admin password and no
password change could ever stick. This helper replaces it:

- The password comes only from the ADMIN_PASSWORD environment
  variable. If it is not set, nothing is created or changed and a
  warning is logged.
- An existing admin's password is NEVER reset here. The owner changes
  it in Django admin; this code only creates the account once.
- The username and email are fixed ('admin',
  'admin@thehangover.com') because the username is not a secret.
"""

import logging

logger = logging.getLogger(__name__)

ADMIN_USERNAME = 'admin'
ADMIN_EMAIL = 'admin@thehangover.com'


def ensure_admin(password):
    """Create the admin superuser once, if it does not exist yet.

    Returns True when the account was created, False otherwise.
    A missing password means "do nothing": no account is created with
    a default password, and an existing account is never touched.
    """
    if not password:
        logger.warning(
            'ADMIN_PASSWORD is not set; the admin account was not '
            'created. Set ADMIN_PASSWORD in the environment to create it.')
        return False

    from django.contrib.auth import get_user_model
    User = get_user_model()
    if User.objects.filter(username=ADMIN_USERNAME).exists():
        return False

    User.objects.create_superuser(ADMIN_USERNAME, ADMIN_EMAIL, password)
    logger.info('Admin superuser created.')
    return True
