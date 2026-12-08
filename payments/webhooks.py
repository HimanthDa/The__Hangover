"""
Provider webhook handling.

No live payment provider is configured for The Hangover, so there is
no webhook to verify yet. When a provider is approved and onboarded:

1. Set PAYMENTS_MODE=production and the provider credentials in the
   environment (never in code or templates).
2. Implement signature verification here using the provider's official
   documentation, validating against the raw request body.
3. Deduplicate events by provider event ID before processing.
4. Apply the verified result through payments.services
   (mark_payment_paid / mark_payment_failed), which are idempotent.
5. Return 200 only after the event has been durably recorded.

Never trust a webhook payload that fails signature verification, and
never apply a payment result from an unverified source.
"""

from django.http import HttpResponse


def handle_provider_webhook(request):
    """Placeholder: no provider is configured, so decline every event."""
    return HttpResponse('No payment provider is configured.', status=503)
