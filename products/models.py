"""
Product and Category models for beverages.
Each drink has name, category, brand, price, description, ingredients, history, image, etc.
Wines include alcohol_percentage and country of origin.
"""

from django.db import models


class Category(models.Model):
    """Category of beverage: Cold Drink, Soft Drink, Wine."""
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name


class Product(models.Model):
    """
    A beverage product (cold drink, soft drink, or wine).
    Includes all required fields: name, category, brand, price, description,
    ingredients, history, image, alcohol % (wines), country of origin.
    """
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    name = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    brand = models.CharField(max_length=150)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    # Volume (e.g. '500ml', '1L')
    volume = models.CharField(max_length=20, blank=True, default='')
    description = models.TextField()
    ingredients = models.TextField(help_text='List of ingredients, one per line or comma-separated')
    history = models.TextField(help_text='History and origin of this drink')
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    # For wines
    alcohol_percentage = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True,
        help_text='Alcohol by volume (e.g. 12.5 for wines)'
    )
    country_of_origin = models.CharField(max_length=100, blank=True)
    # Listing
    featured = models.BooleanField(default=False)
    in_stock = models.BooleanField(default=True)
    # Age-restricted product (wine). Restricted products need age
    # verification to browse and buy. Set in admin; all wines are
    # restricted by default (see migration 0003).
    is_restricted = models.BooleanField(
        default=False,
        help_text='Age-restricted product (for example wine).',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'name']

    def __str__(self):
        return f'{self.name} ({self.brand})'

    @property
    def is_wine(self):
        return self.category.slug == 'wines'

    @property
    def image_url(self):
        if self.image:
            try:
                return self.image.url
            except Exception:
                pass

        from django.templatetags.static import static

        static_map = {
            'iced-green-tea': 'products/Iced Green Tea.webp',
            'sparkling-lemonade': 'products/Sparkling Lemonade.webp',
            'iced-black-coffee': 'products/Iced Black Coffee.webp',
            'lemon-iced-tea': 'products/Lemon Iced Tea.webp',
            'mint-lime-cooler': 'products/Mint Lime Cooler.webp',
            'berry-smoothie': 'products/Berry Smoothie.webp',
            'watermelon-juice': 'products/Watermelon Juice.webp',
            'mango-lassi': 'products/Mango Lassi.webp',
            'coconut-water': 'products/Coconut Water.webp',
            'cold-brew-coffee': 'products/Cold Brew Coffee.webp',
            'classic-cola': 'products/Classic Cola.webp',
            'orange-soda': 'products/Orange Soda.webp',
            'ginger-ale': 'products/Ginger Ale.webp',
            'diet-cola': 'products/Diet Cola.webp',
            'lemon-lime-soda': 'products/Lemon-Lime Soda.webp',
            'grape-soda': 'products/Grape Soda.webp',
            'root-beer': 'products/Root Beer.webp',
            'tonic-water': 'products/Tonic Water.webp',
            'energy-drink-classic': 'products/Energy Drink Classic.webp',
            'club-soda': 'products/Club Soda.webp',
            'cabernet-sauvignon-reserve': 'products/Cabernet Sauvignon.webp',
            'chardonnay-oaked': 'products/Chardonnay.webp',
            'rose-provence': 'products/Rosé.webp',
            'prosecco-sparkling': 'products/Prosecco.webp',
            'pinot-noir': 'products/Pinot Noir.webp',
            'sauvignon-blanc': 'products/Sauvignon Blanc.webp',
            'riesling': 'products/Riesling.webp',
            'malbec-reserva': 'products/Malbec.webp',
            'champagne-brut': 'products/Champagne Brut.webp',
            'ruby-port': 'products/Port Wine.webp',
            'merlot-reserve': 'products/Merlot.webp',
            'shiraz-barossa': 'products/Shiraz.webp',
            'pinot-grigio': 'products/Pinot Grigio.webp',
            'moscato-dasti': 'products/Moscato.webp',
            'tempranillo-reserva': 'products/Tempranillo.webp',
            'green-tea-matcha': 'products/Green Tea.webp',
            'black-tea-assam': 'products/Black Tea Assam.webp',
            'black-tea-darjeeling': 'products/Black Tea Darjeeling.webp',
            'earl-grey-black-tea': 'products/Earl Grey.webp',
            'oolong-tea': 'products/Oolong Tea.webp',
            'white-tea': 'products/White Tea.webp',
            'herbal-tea-chamomile': 'products/Herbal Tea Chamomile.webp',
            'herbal-tea-peppermint': 'products/Herbal Tea Peppermint.webp',
            'puerh-tea': 'products/Pu\'erh Tea.webp',
            'arabica-coffee': 'products/Arabica Coffee.webp',
            'robusta-coffee': 'products/Robusta Coffee.webp',
            'espresso-blend': 'products/Espresso.webp',
            'cold-brew-premium': 'products/Cold Brew Coffee Premium.webp',
            'turkish-coffee': 'products/Turkish Coffee.webp',
            'iced-matcha-latte': 'products/Iced Matcha Latte.webp',
            'strawberry-soda': 'products/Strawberry Soda.webp',
            'masala-chai': 'products/Masala Chai.webp',
            'french-press-coffee': 'products/French Press Coffee.webp',
        }
        rel_path = static_map.get(self.slug)
        if rel_path:
            return static(rel_path)
        return ''

