"""Update the terms and payment policy drafts for real UPI payments.

Non-alcohol orders (soft drinks, tea, coffee) are now payable by real
UPI QR; wine orders stay demo-only. The old drafts said no real money
is collected anywhere, which is no longer true. Editing the seed in
0002 alone would not change rows that already exist, so this
migration updates them in place.
"""

from django.db import migrations


UPDATES = {
    'terms-and-conditions': """The Hangover is a beverage e-commerce store selling in India. Prices are in Indian Rupees.

The whole site is for customers aged 20 or older, because it sells wine. Wine orders are checked again at checkout.

An order is confirmed only after its payment is verified. Placing an order does not by itself confirm it.

Soft drinks, tea and coffee can be paid for by real UPI payment. Wine orders are demo-only for now: no real money is collected for them, and payments shown for wine orders are simulated.

Product information shown is what the store has entered; pack sizes and stock quantities are shown only where the store has provided them.

These terms are a draft and have not been reviewed by the business owner or a lawyer.""",
    'payment-policy': """Payment is by UPI QR code. After placing an order, the customer scans the QR code with any UPI app and pays the exact order total, then submits the UPI transaction reference (UTR) for verification.

An order is confirmed only after the payment is verified against the store's records. Submitting a reference does not mark the order paid by itself.

If a payment fails, check the transaction status in your UPI application. If money has been debited or the transaction remains pending, do not attempt another payment until the original transaction has been reconciled. You can check your order status or contact customer support using your order number and transaction reference.

The store never asks for a UPI PIN, OTP, or banking password.

Soft drinks, tea and coffee are paid for by real UPI payment. Wine orders are demo-only for now: no real money is collected for them.

This policy is a draft: no payment provider is connected yet. It must be updated when a provider is approved and connected.""",
}


def update_policy_bodies(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    for slug, body in UPDATES.items():
        PolicyPage.objects.filter(slug=slug).update(body=body)


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0003_update_failed_payment_and_shipping_wording'),
    ]

    operations = [
        migrations.RunPython(update_policy_bodies, migrations.RunPython.noop),
    ]
