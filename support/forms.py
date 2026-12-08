"""Support request form (Phase 11)."""

from django import forms

from .models import SupportRequest


class SupportRequestForm(forms.ModelForm):
    # Honeypot: a field humans never see (hidden by CSS) and never
    # fill in. Bots that fill every field are rejected silently.
    website = forms.CharField(
        required=False, widget=forms.HiddenInput(),
        label='Leave this empty')

    class Meta:
        model = SupportRequest
        fields = ['name', 'email', 'subject', 'order_number', 'message']
        widgets = {
            'message': forms.Textarea(attrs={'rows': 5}),
            'order_number': forms.TextInput(attrs={
                'placeholder': 'e.g. 6 (optional)'}),
        }

    def clean_website(self):
        if self.cleaned_data.get('website'):
            raise forms.ValidationError('Spam check failed.')
        return ''
