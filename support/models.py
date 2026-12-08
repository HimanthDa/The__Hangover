"""Customer support requests (Phase 11).

A visitor writes in through the contact form; the message is saved
here for the owner to answer in Django admin. There is no email
backend, so nothing is emailed — the admin list is the inbox, and a
request is marked resolved once it has been answered.
"""

from django.db import models


class SupportRequest(models.Model):
    SUBJECT_CHOICES = [
        ('order', 'Order question'),
        ('payment', 'Payment'),
        ('delivery', 'Delivery'),
        ('product', 'Product question'),
        ('other', 'Something else'),
    ]
    STATUS_CHOICES = [
        ('new', 'New'),
        ('in_progress', 'In progress'),
        ('resolved', 'Resolved'),
    ]

    name = models.CharField(max_length=100)
    email = models.EmailField()
    subject = models.CharField(
        max_length=20, choices=SUBJECT_CHOICES, default='other')
    # Free text, not a foreign key: the customer types whatever order
    # number they have, and it may not exist (yet) in the database.
    order_number = models.CharField(
        max_length=20, blank=True,
        help_text='Order number, if the question is about an order.')
    message = models.TextField()
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='new')
    # Staff-only working notes; never shown to the customer.
    internal_note = models.TextField(
        blank=True, help_text='Internal note for staff only.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_subject_display()} from {self.name} ({self.email})'
