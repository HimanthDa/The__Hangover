"""
Views for main pages: Home, About, Contact, Drink History, Wine History.
"""

from datetime import date

from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView
from support.forms import SupportRequestForm
from accounts.models import calculate_age
from products.models import Product
from .forms import NewsletterSignupForm
from .models import NewsletterSignup, Testimonial
from .seo import breadcrumb_list, json_ld, organization_json_ld


def _static_page(request, template, title, description):
    """A simple informational page with breadcrumbs and matching
    BreadcrumbList structured data."""
    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    trail = [('Home', '/'), (title, None)]
    return render(request, template, {
        'breadcrumbs': trail,
        'structured_data': json_ld(
            breadcrumb_list(canonical_host, trail)),
        'meta_description': description,
    })


def home(request):
    """Home page with banner, featured drinks and category cards."""
    # Featured Drinks: purchasable products only. Restricted
    # (demo-only) products never appear here — the homepage shows
    # only items a visitor can actually buy via UPI. Wines stay
    # visible on their own category page with their Demo Only notice.
    # Best Sellers are excluded too, so no drink appears twice on
    # the homepage.
    featured_products = Product.objects.filter(
        is_active=True, in_stock=True, is_restricted=False,
        is_best_seller=False,
    ).select_related('category').order_by('-featured', 'name')[:8]

    # Best Sellers: owner-curated picks only (is_best_seller), never
    # sales-ranked — the store has no sales data yet. Restricted
    # (demo-only) products can never appear here.
    best_sellers = Product.objects.filter(
        is_active=True, in_stock=True, is_best_seller=True,
        is_restricted=False,
    ).select_related('category').order_by('name')[:8]

    # Testimonials: only approved ones, in the owner's order. When
    # there are none, the template hides the section entirely.
    testimonials = Testimonial.objects.filter(
        is_approved=True).order_by('display_order', '-created_at')[:6]

    category_counts = {
        'soft_cold': Product.objects.filter(
            category__slug__in=['soft-drinks', 'cold-drinks'],
            is_active=True, in_stock=True
        ).count(),
        'tea_coffee': Product.objects.filter(
            category__slug__in=['tea', 'coffee'],
            is_active=True, in_stock=True
        ).count(),
        'wines': Product.objects.filter(
            category__slug='wines', is_active=True, in_stock=True
        ).count(),
    }

    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    total_count = Product.objects.filter(
        is_active=True, in_stock=True).count()
    return render(request, 'main/home.html', {
        'featured_products': featured_products,
        'best_sellers': best_sellers,
        'testimonials': testimonials,
        'category_counts': category_counts,
        'structured_data': json_ld(
            organization_json_ld(canonical_host)),
        # Homepage meta description with honest keywords only: no
        # "buy wine online" — wines are demo-only, not for sale.
        # The count keeps the "{N} drinks across" wording the SEO
        # tests pin, with the number from the database.
        'meta_description': (
            'Shop premium beverages online at The Hangover — '
            f'{total_count} drink{"s" if total_count != 1 else ""} '
            'across soft drinks, cold drinks, specialty tea and '
            'coffee, plus a demo-only wine collection. Pay securely '
            'by UPI. Delivery all over India.'),
    })


NEWSLETTER_LIMIT = 5
NEWSLETTER_WINDOW_SECONDS = 60 * 60


@require_POST
def newsletter_signup(request):
    """Save an email for new-arrival and offer updates.

    The address is stored only: there is no email backend, so no
    mail is sent yet. A repeat signup for the same address is a
    no-op (one row per email). Limited to 5 submissions an hour per
    IP, like the contact form.
    """
    form = NewsletterSignupForm(request.POST)
    if not form.is_valid():
        messages.error(
            request, 'Enter a valid email address to subscribe.')
        return redirect('main:home')
    ip = _client_ip(request)
    key = f'newsletter_signups:{ip}'
    sent = cache.get(key, 0)
    if sent >= NEWSLETTER_LIMIT:
        messages.error(
            request,
            'You have signed up several times already. '
            'Please try again later.')
        return redirect('main:home')
    email = form.cleaned_data['email']
    _, created = NewsletterSignup.objects.get_or_create(email=email)
    cache.set(key, sent + 1, NEWSLETTER_WINDOW_SECONDS)
    if created:
        messages.success(
            request,
            'Thanks — you are on the list for new arrivals and '
            'exclusive offers.')
    else:
        messages.success(
            request,
            'That email is already on the list for new arrivals '
            'and exclusive offers.')
    return redirect('main:home')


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
        'Disallow: /payments/',
        'Sitemap: https://the-hangover-ne58.vercel.app/sitemap.xml',
    ]
    return HttpResponse('\n'.join(lines), content_type='text/plain')


def about(request):
    """About page - beverages and wine culture."""
    return _static_page(
        request, 'main/about.html', 'About',
        'About The Hangover — a curated beverage marketplace for soft '
        'drinks, cold drinks, tea, coffee and wines.')


CONTACT_LIMIT = 5
CONTACT_WINDOW_SECONDS = 60 * 60


def _client_ip(request):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def contact(request):
    """Contact page with a support-request form (Phase 11).

    GET shows the form; POST saves a support request and redirects
    back with a thank-you message, so a refresh does not send the
    message twice. A simple per-IP limit — 5 messages an hour —
    stops the form being used to flood the inbox.
    """
    canonical_host = settings.CANONICAL_HOST.rstrip('/')
    trail = [('Home', '/'), ('Contact', None)]
    context = {
        'breadcrumbs': trail,
        'structured_data': json_ld(
            breadcrumb_list(canonical_host, trail)),
        'meta_description': (
            'Contact The Hangover — write to support@thehangover.in with '
            'questions about an order or a drink.'),
    }
    if request.method == 'POST':
        form = SupportRequestForm(request.POST)
        if form.is_valid():
            ip = _client_ip(request)
            key = f'contact_messages:{ip}'
            sent = cache.get(key, 0)
            if sent >= CONTACT_LIMIT:
                messages.error(
                    request,
                    'You have sent several messages already. '
                    'Please wait a while before sending another.')
                context['form'] = form
                return render(request, 'main/contact.html', context)
            form.save()
            cache.set(key, sent + 1, CONTACT_WINDOW_SECONDS)
            messages.success(
                request,
                'Thank you — your message has been received. '
                'We will get back to you by email.')
            return redirect('main:contact')
        context['form'] = form
        return render(request, 'main/contact.html', context)

    context['form'] = SupportRequestForm()
    return render(request, 'main/contact.html', context)


def drink_history(request):
    """Informational page about the history of beverages."""
    return _static_page(
        request, 'main/drink_history.html', 'Drink History',
        'The history of drinks — how soft drinks, cold drinks, tea, '
        'coffee and wine made it to your glass.')


def wine_history(request):
    """Informational page about wine history, types, regions, timeline."""
    return _static_page(
        request, 'main/wine_history.html', 'Wine History',
        'The history of wine — its origins, types, regions and '
        'timeline, from the first vineyards to today.')


def site_history(request):
    """The Hangover history page (brand + website story)."""
    return _static_page(
        request, 'main/site_history.html', 'Brand Story',
        'The story of The Hangover — how a curated beverage '
        'marketplace came to be.')
