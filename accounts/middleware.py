"""Login rate limiting (Phase 10).

A login form with no throttling lets anyone guess passwords
indefinitely. This middleware throttles failed sign-ins per
(IP address, username) — keyed by username as well as IP, because
many customers share one campus Wi-Fi address and one person's
failed attempts must not lock out everyone else on that network.

- 5 failed attempts per username+IP within 15 minutes, then the
  sign-in is refused with HTTP 429 until the window passes.
- A successful sign-in (the view redirects) clears the counter.
- Applies to the customer login and the Django admin login alike.
- The counter lives in the cache, so on Vercel it is per serverless
  instance rather than global — a real limit, but not a perfect one.
"""

from django.core.cache import cache

LOGIN_PATHS = ('/accounts/login/', '/admin/login/')
MAX_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60


def _client_ip(request):
    # Vercel / proxies put the real client first in X-Forwarded-For.
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '')


def _cache_key(ip, username):
    return f'login_attempts:{ip}:{username.lower()[:100]}'


class LoginRateLimitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method != 'POST' or request.path not in LOGIN_PATHS:
            return self.get_response(request)

        username = (request.POST.get('username') or '').strip()
        ip = _client_ip(request)
        key = _cache_key(ip, username)
        attempts = cache.get(key, 0)
        if attempts >= MAX_ATTEMPTS:
            from django.http import HttpResponse
            return HttpResponse(
                'Too many failed sign-in attempts. '
                'Please wait 15 minutes and try again.',
                status=429,
                content_type='text/plain',
            )

        response = self.get_response(request)
        if response.status_code in (301, 302, 303):
            # A redirect after a login POST means success: clear the
            # counter so a user who mistyped a few times is not stuck.
            cache.delete(key)
        elif response.status_code == 200:
            # The login page re-rendered: the sign-in failed.
            cache.set(key, attempts + 1, WINDOW_SECONDS)
        return response
