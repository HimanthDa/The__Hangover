from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'accounts'
    verbose_name = 'User Accounts'

    def ready(self):
        # Lock the default Django admin site to the store owner
        # (accounts.admin_site.patch_admin_site). Imported here, not
        # at module level, so app loading stays import-safe.
        from .admin_site import patch_admin_site
        patch_admin_site()
