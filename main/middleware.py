"""Site-wide middleware (Phase 10).

Content-Security-Policy: the site's scripts all live in one external
file (static/js/main.js) and the only inline <script> is the JSON-LD
data block, which browsers do not execute and CSP does not block.
Inline styles are still used in many templates (123 style="..."
attributes), so style-src keeps 'unsafe-inline' for now — that is a
known weakness to clean up later, not a reason to skip the rest of
the policy. Google Fonts is the only third-party origin the site
loads (Outfit); the demo payment QR is a data: image.
"""

CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src 'self' https://fonts.gstatic.com; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'"
)


class ContentSecurityPolicyMiddleware:
    """Add the Content-Security-Policy header to every response."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response['Content-Security-Policy'] = CSP_POLICY
        return response
