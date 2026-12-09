"""Homepage content models: customer testimonials and newsletter signups.

Both are owner-managed in Django admin. Testimonials render on the
homepage ONLY when at least one approved testimonial exists — the
section is hidden otherwise, so the site never shows invented
quotes. Newsletter signups are stored only: there is no email
backend, so no mail can be sent yet; the addresses are kept for
when email updates are set up.
"""

from django.db import models


class Testimonial(models.Model):
    """A real customer testimonial, shown on the homepage once approved.

    Only testimonials the owner has approved are shown. There are no
    star ratings: the store has no review system, so no rating is
    recorded or displayed.
    """

    customer_name = models.CharField(max_length=100)
    location = models.CharField(
        max_length=100, blank=True,
        help_text='City or area, if the customer shared it.')
    quote = models.TextField(
        help_text='The customer\u2019s own words, as given.')
    is_approved = models.BooleanField(
        default=False,
        help_text='Tick to show this testimonial on the homepage.')
    display_order = models.PositiveIntegerField(
        default=0, help_text='Lower numbers show first.')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['display_order', '-created_at']

    def __str__(self):
        return f'{self.customer_name}: {self.quote[:60]}'


class NewsletterSignup(models.Model):
    """An email address left for new-arrival and offer updates.

    Stored only — no email is sent. Mailouts need an email backend,
    which is not connected yet.
    """

    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.email
