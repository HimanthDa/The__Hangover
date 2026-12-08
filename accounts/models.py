"""
Models for accounts app: Saved payment cards and customer profiles.
"""

from django.db import models
from django.conf import settings
from django.utils import timezone


def calculate_age(date_of_birth, today=None):
    """Calculate a full-year age from a date of birth."""
    if not date_of_birth:
        return None
    today = today or timezone.localdate()
    age = today.year - date_of_birth.year
    if (today.month, today.day) < (date_of_birth.month, date_of_birth.day):
        age -= 1
    return age


class CustomerProfile(models.Model):
    """Extra customer details used for age-restricted products."""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='customer_profile'
    )
    date_of_birth = models.DateField(null=True, blank=True)

    def __str__(self):
        return f'{self.user.username} profile'

    @property
    def age(self):
        return calculate_age(self.date_of_birth)

    @property
    def is_adult(self):
        # The site rule is the configured minimum age (default 20),
        # not 18: the whole site is age-gated because it sells wine.
        age = self.age
        minimum_age = getattr(settings, 'MINIMUM_AGE', 20)
        return age is not None and age >= minimum_age


class SavedAddress(models.Model):
    """A delivery address a customer saved for reuse at checkout.

    Mirrors the checkout form fields (Phase 3's structured address),
    so a saved address can prefill checkout exactly. No payment data
    lives here — only where to deliver.
    """
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_addresses',
    )
    label = models.CharField(
        max_length=50, blank=True,
        help_text='A short name for this address, e.g. Home or Office.',
    )
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    phone = models.CharField(max_length=30, blank=True)
    address = models.CharField(
        max_length=255, help_text='House / flat number.')
    address_line2 = models.CharField(
        max_length=255, blank=True, help_text='Street / locality.')
    landmark = models.CharField(max_length=255, blank=True)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    postal_code = models.CharField(max_length=20)
    country = models.CharField(max_length=100, default='INDIA')
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_default', '-updated_at']

    def __str__(self):
        label = self.label or 'Address'
        return f'{label} — {self.city} {self.postal_code} ({self.user.username})'

    def set_default(self):
        """Make this the user's default address (only one at a time)."""
        SavedAddress.objects.filter(
            user=self.user, is_default=True,
        ).exclude(pk=self.pk).update(is_default=False)
        self.is_default = True
        self.save(update_fields=['is_default'])

    def as_checkout_data(self):
        """Field values in the shape the checkout form expects."""
        return {
            'first_name': self.first_name,
            'last_name': self.last_name,
            'phone': self.phone,
            'address': self.address,
            'address_line2': self.address_line2,
            'landmark': self.landmark,
            'city': self.city,
            'state': self.state,
            'postal_code': self.postal_code,
            'country': self.country,
        }

    @classmethod
    def find_duplicate(cls, user, data):
        """An existing saved address with exactly these fields, if any."""
        return cls.objects.filter(
            user=user,
            first_name=data.get('first_name', ''),
            last_name=data.get('last_name', ''),
            phone=data.get('phone', ''),
            address=data.get('address', ''),
            address_line2=data.get('address_line2', ''),
            landmark=data.get('landmark', ''),
            city=data.get('city', ''),
            state=data.get('state', ''),
            postal_code=data.get('postal_code', ''),
            country=data.get('country', 'INDIA'),
        ).first()


class SavedCard(models.Model):
    """
    Saved payment cards / card history for customer orders.
    """
    CARD_BRAND_CHOICES = [
        ('visa', 'Visa'),
        ('mastercard', 'Mastercard'),
        ('rupay', 'RuPay'),
        ('amex', 'American Express'),
        ('other', 'Other'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='saved_cards'
    )
    cardholder_name = models.CharField(max_length=100)
    card_brand = models.CharField(max_length=30, choices=CARD_BRAND_CHOICES, default='visa')
    last_four = models.CharField(max_length=4)
    expiry_month = models.CharField(max_length=2)
    expiry_year = models.CharField(max_length=4)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-last_used']

    def __str__(self):
        return f"{self.get_card_brand_display()} ending in {self.last_four} ({self.cardholder_name})"
