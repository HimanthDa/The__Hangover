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

    Phase 5 fields (SKU, stock, specifications) are all optional:
    no product information is invented. A field left empty simply
    means the store has not supplied that detail yet, and the
    templates hide it instead of showing a made-up value.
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
    # Best Seller: owner-curated pick for the homepage Best Sellers
    # section. This is NOT a sales ranking — the store has no sales
    # data yet. The owner flags picks in the staff dashboard (or
    # admin); the section shows flagged products only.
    is_best_seller = models.BooleanField(
        default=False,
        help_text='Show in the Best Sellers section on the homepage. '
                  'A curated pick by the owner, not a sales ranking.',
    )
    in_stock = models.BooleanField(default=True)
    # Age-restricted product (wine). Restricted products need age
    # verification to browse and buy. Set in admin; all wines are
    # restricted by default (see migration 0003).
    is_restricted = models.BooleanField(
        default=False,
        help_text='Age-restricted product (for example wine).',
    )
    # --- Phase 5: catalogue and inventory fields (all optional) ---
    # Stock-keeping unit. Auto-generated from the category and the
    # product id when left blank (THG-WIN-0001); editable in admin.
    sku = models.CharField(
        max_length=50, unique=True, null=True, blank=True,
        help_text='Leave blank to auto-generate from the category and id.',
    )
    subcategory = models.CharField(max_length=100, blank=True)
    variant = models.CharField(
        max_length=100, blank=True,
        help_text='Product variant, for example "Classic" or "Diet".',
    )
    # Structured net quantity; package_size is the display string
    # (for example "750 ml bottle"). volume is the legacy display field.
    net_quantity = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True)
    quantity_unit = models.CharField(
        max_length=10, blank=True,
        choices=[('ml', 'ml'), ('L', 'L'), ('g', 'g'), ('kg', 'kg')],
        help_text='Unit for the net quantity: ml, L, g or kg.')
    package_size = models.CharField(
        max_length=50, blank=True,
        help_text='Display pack size, for example "750 ml bottle".')
    # Stock on hand. NULL means unknown: the store has not counted
    # this product, so orders are not blocked by it (the old
    # in_stock behaviour). A number enforces the limit.
    stock_quantity = models.PositiveIntegerField(
        null=True, blank=True,
        help_text='Units in stock. Leave blank when unknown — orders '
                  'are then not limited by stock.')
    manufacturer = models.CharField(max_length=150, blank=True)
    storage_instructions = models.TextField(blank=True)
    preparation_instructions = models.TextField(blank=True)
    nutritional_info = models.TextField(
        blank=True, help_text='Nutritional information where applicable.')
    flavour = models.CharField(
        max_length=150, blank=True,
        help_text='Flavour / flavour profile.')
    sugar_info = models.CharField(max_length=200, blank=True)
    packaging_type = models.CharField(max_length=100, blank=True)
    # Tea and coffee specifics.
    tea_type = models.CharField(max_length=100, blank=True)
    bean_variety = models.CharField(max_length=100, blank=True)
    roast_level = models.CharField(max_length=50, blank=True)
    grind_type = models.CharField(max_length=50, blank=True)
    caffeine_info = models.CharField(max_length=200, blank=True)
    brewing_recommendations = models.TextField(blank=True)
    # Active status: inactive products stay in the database (and in
    # old orders) but are hidden from the shop.
    is_active = models.BooleanField(
        default=True,
        help_text='Untick to hide this product from the shop without deleting it.')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category', 'name']

    def __str__(self):
        return f'{self.name} ({self.brand})'

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.sku:
            prefix = self.category.slug.replace('-', '')[:3].upper()
            sku = f'THG-{prefix}-{self.pk:04d}'
            # Two-step save: the id only exists after the first save.
            # This runs only when the SKU was blank, so an explicitly
            # set SKU is never overwritten.
            Product.objects.filter(pk=self.pk).update(sku=sku)
            self.sku = sku

    @property
    def package_display(self):
        """What the card/detail page shows for pack size, if known."""
        if self.package_size:
            return self.package_size
        if self.net_quantity is not None and self.quantity_unit:
            qty = ('%g' % self.net_quantity)
            return f'{qty} {self.quantity_unit}'
        return self.volume or ''

    @property
    def is_low_stock(self):
        """True when a counted stock is down to 5 or fewer units."""
        return (self.stock_quantity is not None
                and 0 < self.stock_quantity <= 5)

    @property
    def is_available(self):
        """True when the product can be bought right now."""
        if not self.is_active or not self.in_stock:
            return False
        return self.stock_quantity is None or self.stock_quantity > 0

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

