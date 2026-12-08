"""SEO helpers: JSON-LD structured data (Phase 9).

Everything here is built only from real site data. No reviews,
ratings, stock quantities or prices are invented: Product offers
carry the real price and the real in-stock flag, and no
aggregateRating block is ever emitted because the site has no
reviews.
"""

import json


def json_ld(data):
    """Render a dict as a JSON string safe inside a
    <script type="application/ld+json"> tag. json.dumps escapes the
    quotes; the </ replacement stops a stray </script> in a product
    name from closing the tag early."""
    return json.dumps(data, ensure_ascii=False).replace('</', '<\\/')


def absolute(canonical_host, path):
    return canonical_host.rstrip('/') + path


def graph_json_ld(*docs):
    """Combine several JSON-LD documents into one @graph document, so
    a page can carry e.g. a BreadcrumbList and a Product in a single
    <script type="application/ld+json"> tag."""
    graph = []
    for doc in docs:
        entry = {k: v for k, v in doc.items() if k != '@context'}
        graph.append(entry)
    return {
        '@context': 'https://schema.org',
        '@graph': graph,
    }


def breadcrumb_list(canonical_host, trail):
    """BreadcrumbList from [(name, path or None)] — the last item is
    the current page and gets no URL."""
    items = []
    for i, (name, path) in enumerate(trail, start=1):
        entry = {
            '@type': 'ListItem',
            'position': i,
            'name': name,
        }
        if path:
            entry['item'] = absolute(canonical_host, path)
        items.append(entry)
    return {
        '@context': 'https://schema.org',
        '@type': 'BreadcrumbList',
        'itemListElement': items,
    }


def organization_json_ld(canonical_host):
    """Organization + WebSite (with the site's real search) for the
    home page."""
    return {
        '@context': 'https://schema.org',
        '@graph': [
            {
                '@type': 'Organization',
                'name': 'The Hangover',
                'url': canonical_host,
                'description': (
                    'A curated beverage marketplace: soft drinks, cold '
                    'drinks, tea, coffee and wines.'),
            },
            {
                '@type': 'WebSite',
                'name': 'The Hangover',
                'url': canonical_host,
                'potentialAction': {
                    '@type': 'SearchAction',
                    'target': {
                        '@type': 'EntryPoint',
                        'urlTemplate': absolute(
                            canonical_host, '/products/?q={search_term_string}'),
                    },
                    'query-input': 'required name=search_term_string',
                },
            },
        ],
    }


def product_json_ld(product, canonical_host, product_path):
    """Product + Offer for a product detail page. Price and
    availability come from the product itself."""
    data = {
        '@context': 'https://schema.org',
        '@type': 'Product',
        'name': product.name,
        'description': product.description or product.name,
        'brand': {'@type': 'Brand', 'name': product.brand},
        'url': absolute(canonical_host, product_path),
        'offers': {
            '@type': 'Offer',
            'price': str(product.price),
            'priceCurrency': 'INR',
            'availability': (
                'https://schema.org/InStock' if product.in_stock
                else 'https://schema.org/OutOfStock'),
            'url': absolute(canonical_host, product_path),
        },
    }
    if product.image_url:
        image = product.image_url
        if image.startswith('/'):
            image = absolute(canonical_host, image)
        data['image'] = image
    return data
