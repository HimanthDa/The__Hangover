"""Seed the nine policy pages as DRAFTS.

Every page states only what is actually true about the store today,
and names what is still missing. Nothing here is a final policy:
the business owner must review each page and clear its draft flag
in the admin before it can be relied on.
"""

from django.db import migrations


DRAFTS = [
    (
        'shipping-policy',
        'Shipping Policy',
        """The Hangover sells beverages online in India. Delivery is arranged by the store after an order is placed and its payment is verified.

Delivery areas, charges and times are set by the store in its delivery zones. Enter your delivery PIN code at checkout to check whether delivery is available. If a delivery zone covers the PIN, the delivery charge (if any) is shown before the order is placed and added to the total. If no zone covers the PIN, delivery is currently unavailable for that PIN code and the order cannot be placed — contact customer support for assistance.

Delivery times shown at checkout are estimates given by the store for that zone.

This policy is a draft: delivery areas, charges and timelines are not final until the business owner sets them.""",
    ),
    (
        'return-and-refund-policy',
        'Return and Refund Policy',
        """A refund can be requested from the payment page, the order page, or Payment History, for a verified payment.

Requests are reviewed by the store. An approved refund is returned to the payment method used for the order. Approval is not the same as the money being returned: a refund is complete only when the money has actually been returned.

The refundable amount is the amount paid, minus any refunds already made for that payment. Only one refund request can be open for a payment at a time.

A refund request does not move money by itself; the store approves and completes it.

If money was debited for a failed or pending payment, do not pay again until the original transaction is reconciled. Contact customer support with the order number and transaction reference.

This policy is a draft: the store has not yet set rules for return windows, return shipping, or which items can be returned. Those rules must be added by the business owner before this policy is final.""",
    ),
    (
        'privacy-policy',
        'Privacy Policy',
        """What the store collects: name, email, phone, delivery address, order details, and (for age-restricted products) the fact that age was verified. The raw date of birth entered at the age gate is not stored; only the verified flag is kept.

What the store does not collect: card numbers, CVV, UPI PINs or passwords. Payments are made through UPI apps; the store only sees the transaction reference the customer submits.

How the information is used: to fulfil orders, verify payments, answer support messages, and (for age-restricted products) to check eligibility.

For questions about personal data, write to support@thehangover.in.

This policy is a draft: it is a summary of current practice, not a complete legal privacy policy. The business owner should have it reviewed before it is relied on.""",
    ),
    (
        'terms-and-conditions',
        'Terms and Conditions',
        """The Hangover is a beverage e-commerce store selling in India. Prices are in Indian Rupees.

The whole site is for customers aged 20 or older, because it sells wine. Wine orders are checked again at checkout.

An order is confirmed only after its payment is verified. Placing an order does not by itself confirm it.

Soft drinks, tea and coffee can be paid for by real UPI payment. Wine orders are demo-only for now: no real money is collected for them, and payments shown for wine orders are simulated.

Product information shown is what the store has entered; pack sizes and stock quantities are shown only where the store has provided them.

These terms are a draft and have not been reviewed by the business owner or a lawyer.""",
    ),
    (
        'payment-policy',
        'Payment Policy',
        """Payment is by UPI QR code. After placing an order, the customer scans the QR code with any UPI app and pays, then submits the UPI transaction reference (UTR) for verification.

An order is confirmed only after the payment is verified against the store's records. Submitting a reference does not mark the order paid by itself.

If a payment fails, check the transaction status in your UPI application. If money has been debited or the transaction remains pending, do not attempt another payment until the original transaction has been reconciled. You can check your order status or contact customer support using your order number and transaction reference.

The store never asks for a UPI PIN, OTP, or banking password.

Soft drinks, tea and coffee are paid for by real UPI payment. Wine orders are demo-only for now: no real money is collected for them.

This policy is a draft: no payment provider is connected yet. It must be updated when a provider is approved and connected.""",
    ),
    (
        'cancellation-policy',
        'Cancellation Policy',
        """To cancel an order, write to support@thehangover.in with the order number.

Whether an order can be cancelled depends on its status: an order that has already been dispatched cannot be cancelled.

If a cancelled order was already paid, the customer can request a refund through the site, and the store reviews it.

This policy is a draft: the store has not yet set a cancellation window. The business owner must set it before this policy is final.""",
    ),
    (
        'responsible-drinking',
        'Responsible Drinking and Eligibility',
        """The Hangover sells wine, which is an age-restricted product. The whole site is for customers aged 20 or older.

Wine product pages and wine orders are checked for age. Customers below 20 cannot order wine.

Alcohol should be consumed responsibly. The store does not sell alcohol to anyone below the legal drinking age.

This policy is a draft: the legal drinking age varies by state in India. The 20+ rule is the store's current rule; the business owner must confirm the correct rule for each delivery state before relying on it.""",
    ),
    (
        'contact-us',
        'Contact Us and Customer Support',
        """Email: support@thehangover.in

For help with an order, include the order number. For help with a payment, include the payment reference shown on the payment page.

The FAQ on the home page answers common questions about ordering, payment, delivery and refunds.

This policy is a draft: support hours and response times are not yet set. The business owner must add them.""",
    ),
    (
        'grievance-redressal',
        'Grievance Redressal',
        """If a complaint is not resolved through customer support, write to support@thehangover.in with the order number and the details of the complaint.

The store will acknowledge the complaint and share the outcome.

This policy is a draft: under Indian e-commerce rules, the store must appoint a grievance officer and publish their name and contact details. No grievance officer has been appointed yet; the business owner must appoint one and update this page before it is final.""",
    ),
]


def seed_drafts(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    for slug, title, body in DRAFTS:
        PolicyPage.objects.update_or_create(
            slug=slug, defaults={'title': title, 'body': body, 'is_draft': True},
        )


def unseed_drafts(apps, schema_editor):
    PolicyPage = apps.get_model('policies', 'PolicyPage')
    PolicyPage.objects.filter(
        slug__in=[slug for slug, _, _ in DRAFTS],
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('policies', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(seed_drafts, unseed_drafts),
    ]
