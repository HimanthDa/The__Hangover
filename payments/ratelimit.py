"""
Rate limiting for payment endpoints, using Django's cache.

Keeps the payment status button from being hammered. This is a
simple fixed-window limiter, not a replacement for provider-side
limits or a WAF.
"""

from functools import wraps

from django.contrib import messages
from django.core.cache import cache
from django.shortcuts import redirect


def rate_limit(key_prefix, limit, window_seconds):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            ip = request.META.get('REMOTE_ADDR', 'unknown')
            key = f'payrl:{key_prefix}:{ip}:{kwargs.get("payment_uuid", "")}'
            count = cache.get(key, 0)
            if count >= limit:
                messages.error(
                    request,
                    'Too many status checks. Please wait a minute and try again.',
                )
                payment_uuid = kwargs.get('payment_uuid')
                if payment_uuid:
                    return redirect('payments:pay', payment_uuid=payment_uuid)
                return redirect('main:home')
            cache.set(key, count + 1, timeout=window_seconds)
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
