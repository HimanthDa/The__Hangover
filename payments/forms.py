from decimal import Decimal

from django import forms


class ManualVerificationForm(forms.Form):
    """Customer submits the UPI transaction reference (UTR) after paying.

    A UPI transaction reference (UTR) is 12 digits. Whitespace is
    removed before checking, so a reference copied with spaces still
    works; anything that is not 12 digits is rejected with a clear
    error instead of reaching verification.
    """

    customer_reference = forms.CharField(
        max_length=100,
        label='UPI transaction reference (UTR)',
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. 123456789012',
            'autocomplete': 'off',
            'maxlength': '100',
        }),
    )

    def clean_customer_reference(self):
        reference = ''.join(
            str(self.cleaned_data.get('customer_reference') or '').split())
        if not reference:
            raise forms.ValidationError(
                'Enter your UPI transaction reference (UTR).')
        if not reference.isdigit() or len(reference) != 12:
            raise forms.ValidationError(
                'Enter the 12-digit UTR from your UPI app. It is the '
                'number shown next to the payment in your transaction '
                'history.')
        return reference


class RefundRequestForm(forms.Form):
    """Customer requests a full or partial refund for a paid payment."""

    amount = forms.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal('0.01'),
        label='Refund amount (₹)',
        widget=forms.NumberInput(attrs={
            'step': '0.01', 'min': '0.01', 'inputmode': 'decimal',
        }),
    )
    reason = forms.CharField(
        label='Reason for the refund',
        widget=forms.Textarea(attrs={
            'rows': 3,
            'placeholder': 'Tell us what went wrong — for example, a damaged bottle or a wrong item delivered.',
        }),
    )
