"""Forms for the main app: newsletter signup."""

from django import forms

from .models import NewsletterSignup


class NewsletterSignupForm(forms.ModelForm):
    """Capture an email for new-arrival and offer updates."""

    class Meta:
        model = NewsletterSignup
        fields = ['email']
        widgets = {
            'email': forms.EmailInput(attrs={
                'placeholder': 'Your email address',
                'aria-label': 'Email address',
                'required': True,
            }),
        }
