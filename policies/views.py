"""Policy page view: one page per slug, 404 when it does not exist."""

from django.shortcuts import get_object_or_404, render

from .models import PolicyPage


def policy_detail(request, slug):
    page = get_object_or_404(PolicyPage, slug=slug)
    return render(request, 'policies/policy.html', {'page': page})
