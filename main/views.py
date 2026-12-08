"""
Views for main pages: Home, About, Contact, Drink History, Wine History.
"""

from datetime import date

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView
from accounts.models import calculate_age
from products.models import Product


def home(request):
    """Home page with banner, featured drinks and category cards."""
    featured_products = Product.objects.filter(
        in_stock=True,
    ).select_related('category').order_by('-featured', 'name')[:8]

    category_counts = {
        'soft_cold': Product.objects.filter(
            category__slug__in=['soft-drinks', 'cold-drinks'], in_stock=True
        ).count(),
        'tea_coffee': Product.objects.filter(
            category__slug__in=['tea', 'coffee'], in_stock=True
        ).count(),
        'wines': Product.objects.filter(
            category__slug='wines', in_stock=True
        ).count(),
    }

    return render(request, 'main/home.html', {
        'featured_products': featured_products,
        'category_counts': category_counts,
    })


@require_POST
def age_verify(request):
    """Server-side age check for the homepage gate.

    POST a date of birth; if the visitor meets the configured minimum
    age, mark the session as age-verified so restricted product pages
    can be served. Returns JSON.

    Privacy: only the verified flag is stored in the session. The date
    of birth itself is never kept — the checkout asks for it again if
    a restricted product is being bought.
    """
    minimum_age = getattr(settings, 'MINIMUM_AGE', 20)
    dob_raw = (request.POST.get('date_of_birth') or '').strip()
    try:
        year, month, day = (int(part) for part in dob_raw.split('-'))
        dob = date(year, month, day)
    except (ValueError, TypeError):
        return JsonResponse(
            {'ok': False, 'error': 'Enter a valid date of birth.'}, status=400
        )
    if dob > date.today():
        return JsonResponse(
            {'ok': False, 'error': 'Date of birth cannot be in the future.'},
            status=400,
        )
    if calculate_age(dob) >= minimum_age:
        request.session['age_verified'] = True
        return JsonResponse({'ok': True})
    return JsonResponse(
        {'ok': False,
         'error': f'You must be {minimum_age} or older to visit The Hangover.'},
        status=403,
    )


def robots_txt(request):
    """Plain-text robots file, pointing at the live sitemap."""
    lines = [
        'User-agent: *',
        'Disallow: /admin/',
        'Disallow: /accounts/',
        'Disallow: /cart/',
        'Disallow: /orders/',
        'Sitemap: https://the-hangover-ne58.vercel.app/sitemap.xml',
    ]
    return HttpResponse('\n'.join(lines), content_type='text/plain')


def about(request):
    """About page - beverages and wine culture."""
    return render(request, 'main/about.html')


def contact(request):
    """Contact page. Can be extended with a contact form and email."""
    return render(request, 'main/contact.html')


def drink_history(request):
    """Informational page about the history of beverages."""
    return render(request, 'main/drink_history.html')


def wine_history(request):
    """Informational page about wine history, types, regions, timeline."""
    return render(request, 'main/wine_history.html')


def site_history(request):
    """The Hangover history page (brand + website story)."""
    return render(request, 'main/site_history.html')
