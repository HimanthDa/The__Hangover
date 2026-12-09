"""Update the shipping, payment and return-and-refund policy drafts.

The wording about failed payments and uncovered PIN codes was wrong:
it promised no charge for a failed attempt, and said an order with no
delivery zone would go through with no fee. Both are corrected here
to match the checkout behaviour (unsupported PINs block ordering) and
the honest failed-payment wording. Editing the seed in 0002 alone
would not change rows that already exist, so this migration updates
them in place.
"""

from django.db import migrations


UPDATES = {
    'shipping-policy': """The Hangover sells beverages online in India. Delivery is arranged by the store after an order is placed and its payment is verified.

Delivery areas, charges and times are set by the store in its delivery zones. Enter your delivery PIN code at checkout to check whether delivery is available. If a delivery zone covers the PIN, the delivery charge (if any) is shown before the order is placed and added to the total. If no zone covers the PIN, delivery is currently unavailable for that PIN code and the order cannot be placed — contact customer support for assistance.

Delivery times shown at checkout are estimates given by the store for that zone.

This policy is a draft: delivery areas, charges and timelines are not final until the business owner sets them.""",
    'return-and-refund-policy': """A refund can be requested from the payment page, the order page, or Payment History, for a verified payment.

Requests are reviewed by the store. An approved refund is returned to the payment method used for the order. Approval is not the same as the money being returned: a refund is complete only when the money has actually been returned.

The refundable amount is the amount paid, minus any refunds already made for that payment. Only one refund request can be open for a payment at a time.

A refund request does not move money by itself; the store approves and completes it.

If money was debited for a failed or pending payment, do not pay again until the original transaction is reconciled. Contact customer support with the order number and transaction reference.

This policy is a draft: the store has not yet set rules for return windows, return shipping, or which items can be returned. Those rules must be added by the business owner before this policy is final.""",
    'payment-policy': """Payment is by UPI QR code. After placing an order, the customer scans the QR code with any UPI app and pays, then submits the UPI transaction reference (UTR) for verification.

An order is confirmed only after the payment is verified against the store's records. Submitting a reference does not mark the order paid by itself.

If a payment fails, check the transaction status in your UPI application. If money has been debited or the transaction remains pending, do not attempt another payment until the original transaction has been reconciled. You can check your order status or contact customer support using your order number and transaction reference.

The store never asks for a UPI PIN, OTP, or banking password.

The site is currently in demo mode: payments are simulated and no real money moves.

This policy is a draft: no payment provider is connected yet. It must be updated when a provider is approved and connected.""",
}


def update_policy_bodies(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    for slug, body in UPDATES.items():
        PolicyPage.objects.filter(slug=slug).update(body=body)


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0002_seed_draft_policies'),
    ]

    operations = [
        migrations.RunPython(update_policy_bodies, migrations.RunPython.noop),
    ]
