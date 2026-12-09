"""Sitemaps for The Hangover: static pages, categories, products."""

from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from products.models import Category, Product


class StaticSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        return [
            'main:home',
            'main:about',
            'main:contact',
            'main:site_history',
            'main:drink_history',
            'main:wine_history',
            'products:list',
        ]

    def location(self, item):
        return reverse(item)


class CategorySitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        return Category.objects.all()

    def location(self, obj):
        return reverse('products:list_by_category', args=[obj.slug])


class ProductSitemap(Sitemap):
    changefreq = 'weekly'
    priority = 0.6

    def items(self):
        return Product.objects.filter(is_active=True, in_stock=True)

    def location(self, obj):
        return reverse('products:detail', args=[obj.slug])

    def lastmod(self, obj):
        return obj.updated_at
