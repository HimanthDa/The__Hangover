"""Policy page view: one page per slug, 404 when it does not exist."""

from django.conf import settings
from django.shortcuts import get_object_or_404, render
from django.urls import reverse

from main.seo import breadcrumb_list, json_ld

from .models import PolicyPage


def policy_detail(request, slug):
    page = get_object_or_404(PolicyPage, slug=slug)
    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    trail = [
        ('Home', '/'),
        ('Policies', None),
        (page.title, None),
    ]
    # The Policies list itself has no page; the trail's middle item is
    # a label, so the structured data uses Home + the page only.
    structured_trail = [('Home', '/'), (page.title, None)]
    return render(request, 'policies/policy.html', {
        'page': page,
        'breadcrumbs': trail,
        'structured_data': json_ld(
            breadcrumb_list(canonical_host, structured_trail)),
        'meta_description': (
            f'{page.title} — The Hangover. '
            'Read the store policy before ordering.'),
    })
