"""Business policy pages.

Each page is a PolicyPage row editable in the admin. Pages ship as
DRAFTS: the banner on a draft page says so plainly, and the text
itself states what is still missing. A draft must not be presented
as the store's final policy — the business owner reviews the text
and clears the draft flag in the admin when it is approved.
"""

from django.db import models


class PolicyPage(models.Model):
    slug = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=200)
    body = models.TextField(
        help_text='Plain text, one paragraph per line break. '
                  'Only state what is actually true about the store.',
    )
    is_draft = models.BooleanField(
        default=True,
        help_text='Draft pages show a banner saying they are not the '
                  'final policy. Clear this only when the business '
                  'owner has approved the text.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['title']

    def __str__(self):
        return self.title
