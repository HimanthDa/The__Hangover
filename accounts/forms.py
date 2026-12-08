"""Forms for the customer account pages (Phase 8)."""

from django import forms
from django.contrib.auth import get_user_model

from .models import SavedAddress

User = get_user_model()


class SavedAddressForm(forms.ModelForm):
    """Add a delivery address to the customer's saved addresses."""

    class Meta:
        model = SavedAddress
        fields = [
            'label', 'first_name', 'last_name', 'phone',
            'address', 'address_line2', 'landmark',
            'city', 'state', 'postal_code', 'country',
            'is_default',
        ]
        widgets = {
            'label': forms.TextInput(attrs={'placeholder': 'Home'}),
            'address': forms.TextInput(
                attrs={'placeholder': 'Flat 302, Sunrise Apartments'}),
            'address_line2': forms.TextInput(
                attrs={'placeholder': 'MG Road, near City Mall'}),
            'landmark': forms.TextInput(
                attrs={'placeholder': 'Opposite the post office'}),
            'postal_code': forms.TextInput(
                attrs={'inputmode': 'numeric', 'pattern': '[0-9]{6}'}),
        }

    def clean(self):
        # Cross-field check: the PIN rule depends on the country, and
        # country is cleaned after postal_code, so this cannot live in
        # clean_postal_code (cleaned_data has no country yet there).
        cleaned = super().clean()
        code = (cleaned.get('postal_code') or '').strip()
        country = (cleaned.get('country') or '').strip().upper()
        if country == 'INDIA' and (len(code) != 6 or not code.isdigit()):
            self.add_error(
                'postal_code', 'Enter a valid 6-digit PIN code.')
        return cleaned


class ProfileForm(forms.ModelForm):
    """Edit the customer's name and email (account settings)."""

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'email']

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip()
        if not email:
            raise forms.ValidationError('Enter an email address.')
        # Same rule as the accounts API (Phase 1): one account per email.
        clash = User.objects.filter(email__iexact=email).exclude(
            pk=self.instance.pk).exists()
        if clash:
            raise forms.ValidationError(
                'Another account already uses this email address.')
        return email
