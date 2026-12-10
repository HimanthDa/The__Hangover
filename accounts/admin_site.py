"""Owner-only Django admin.

The default admin site is patched in place — no second AdminSite
instance is created, so every ModelAdmin registered on
django.contrib.admin.site keeps working. Two locks, both using
the shared accounts.owner.is_owner check:

- admin.site.login_form is OwnerAdminAuthenticationForm, which
  refuses a non-owner staff user at the login form itself.
- admin.site.has_permission only returns True for an active,
  staff, owner user, so every admin_view redirects anyone else
  to the admin login page. It is assigned as an instance
  attribute, so it is called with just (request), not (self,
  request) — assigning it as a class method on the instance
  would pass the site as an extra argument and break.
"""

from django.contrib import admin
from django.contrib.admin.forms import AdminAuthenticationForm
from django.core.exceptions import ValidationError

from .owner import is_owner


class OwnerAdminAuthenticationForm(AdminAuthenticationForm):
    """Admin login form that only the store owner may pass."""

    def confirm_login_allowed(self, user):
        super().confirm_login_allowed(user)
        if not is_owner(user):
            raise ValidationError(
                'This admin area is for the owner only.')


def patch_admin_site():
    """Apply the owner-only lock to the default admin site."""
    admin.site.login_form = OwnerAdminAuthenticationForm

    def _has_permission(request):
        user = getattr(request, 'user', None)
        return bool(
            user is not None
            and user.is_active
            and user.is_staff
            and is_owner(user))

    admin.site.has_permission = _has_permission
