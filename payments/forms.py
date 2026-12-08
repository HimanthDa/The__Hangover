from decimal import Decimal

from django import forms


class ManualVerificationForm(forms.Form):
    """Customer submits the UPI transaction reference (UTR) after paying."""

    customer_reference = forms.CharField(
        max_length=100,
        label='UPI transaction reference (UTR)',
        widget=forms.TextInput(attrs={
            'placeholder': 'e.g. 123456789012',
            'autocomplete': 'off',
            'maxlength': '100',
        }),
    )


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
