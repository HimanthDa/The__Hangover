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
