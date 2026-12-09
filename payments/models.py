"""
Payment models for The Hangover.

Design notes
------------
* A Payment is created for every order at checkout. Its status is the
  single source of truth for whether money was received. An Order is
  never marked paid by a customer clicking a button: only a verified
  payment (provider verification, or an admin verifying a UPI
  transaction reference against the bank statement) moves a Payment
  to ``paid``.
* PaymentAttempt keeps one row per payment attempt so retries never
  overwrite history.
* PaymentEvent is the audit trail: every status change is logged with
  who made it and why.
* Refund is the refund lifecycle model. The customer-facing refund
  request flow is a later phase; the model and admin workflow ship
  now so refunds are never recorded ad-hoc.
* Demo mode (PAYMENTS_MODE=demo, the default) uses clearly labelled
  simulated payments. No real money moves and no real personal UPI
  details are shown. Production mode requires an approved provider
  and refuses to run simulated payments.
"""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


PAYMENT_STATUSES = [
    ('pending', 'Pending'),
    # Customer submitted a transaction reference; an admin must verify it.
    ('submitted', 'Submitted'),
    # No 'processing' status: manual verification goes straight from
    # 'submitted' to 'paid'/'failed'. There is no provider-side
    # processing step to represent, and a processing payment could
    # wrongly auto-expire (see Payment.is_expired). Removed in the
    # Phase 2/3/4 work (Dec 2026); no payment ever held that status.
    ('paid', 'Paid'),
    ('failed', 'Failed'),
    ('expired', 'Expired'),
    ('cancelled', 'Cancelled'),
    ('partially_refunded', 'Partially Refunded'),
    ('refunded', 'Refunded'),
]

# A payment in one of these statuses has had money verified as
# received for the order; a second payment must never be taken for it.
PAYMENT_VERIFIED_STATUSES = ('paid', 'partially_refunded', 'refunded')

# Statuses after which a payment can never move again. Used by the
# service layer and by the partial unique index on the UTR below.
PAYMENT_FINAL_STATUSES = (
    'paid', 'failed', 'expired', 'cancelled', 'refunded',
)

PAYMENT_METHODS = [
    ('upi_qr', 'UPI QR'),
    ('demo', 'Demo (simulated)'),
]

REFUND_STATUSES = [
    ('requested', 'Requested'),
    ('under_review', 'Under Review'),
    ('approved', 'Approved'),
    ('processing', 'Processing'),
    ('completed', 'Completed'),
    ('rejected', 'Rejected'),
    ('failed', 'Failed'),
]


class Payment(models.Model):
    """One payment for one order. Amount and currency are server-set."""

    uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    order = models.ForeignKey(
        'orders.Order', on_delete=models.PROTECT,
        related_name='payments',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='payments',
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3, default='INR')
    method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default='upi_qr')
    provider = models.CharField(max_length=50, default='demo')
    # Unique reference shown to the customer (e.g. THG-20261208-000123).
    provider_order_ref = models.CharField(max_length=100, unique=True)
    # Reference returned by the provider after a successful payment.
    provider_payment_ref = models.CharField(max_length=200, blank=True)
    # Reference verified against the bank/provider statement.
    verified_reference = models.CharField(max_length=200, blank=True)
    # Amount independently verified as received (must equal `amount`).
    verified_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True)
    # Who verified the payment (admin username, 'demo', or provider name).
    verified_by = models.CharField(max_length=150, blank=True)
    # Transaction reference typed in by the customer after paying
    # (UPI UTR). Never trusted on its own; an admin must verify it.
    customer_reference = models.CharField(max_length=100, blank=True)
    verification_requested_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=PAYMENT_STATUSES, default='pending')
    failure_reason = models.CharField(max_length=255, blank=True)
    refunded_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order', 'status']),
            models.Index(fields=['status', 'created_at']),
            models.Index(fields=['provider_order_ref']),
        ]
        constraints = [
            # One live transaction reference (UTR) can pay for one
            # payment only. The application layer rejects duplicates
            # first; this partial unique index is the backstop for
            # two submissions that race past that check. It covers
            # only live (non-terminal) payments that carry a
            # reference: a failed/expired/cancelled payment keeps
            # its reference without blocking a new attempt, and
            # pending payments carry no reference yet (blank strings
            # are excluded, so any number of them can coexist).
            models.UniqueConstraint(
                fields=['customer_reference'],
                condition=(
                    ~models.Q(status__in=PAYMENT_FINAL_STATUSES)
                    & ~models.Q(customer_reference='')
                ),
                name='unique_live_customer_reference',
            ),
        ]

    def __str__(self):
        return f'Payment {self.provider_order_ref} ({self.get_status_display()})'

    @property
    def is_expired(self):
        # A submitted reference is evidence money may have moved, so a
        # submitted payment never auto-expires: it waits for an admin
        # to verify it or mark it failed. Only an untouched pending
        # session can expire.
        return (
            self.status == 'pending'
            and self.expires_at is not None
            and timezone.now() > self.expires_at
        )

    @property
    def is_demo(self):
        return self.provider == 'demo'


class PaymentAttempt(models.Model):
    """One row per payment attempt for a Payment. Never overwritten."""

    payment = models.ForeignKey(
        Payment, on_delete=models.CASCADE, related_name='attempts',
    )
    attempt_no = models.PositiveIntegerField()
    status = models.CharField(max_length=20, choices=PAYMENT_STATUSES, default='pending')
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['attempt_no']
        unique_together = [('payment', 'attempt_no')]

    def __str__(self):
        return f'Attempt {self.attempt_no} for {self.payment.provider_order_ref}'


class PaymentEvent(models.Model):
    """Audit trail for payment status changes."""

    payment = models.ForeignKey(
        Payment, on_delete=models.CASCADE, related_name='events',
    )
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    actor = models.CharField(max_length=150, blank=True)
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return (
            f'{self.payment.provider_order_ref}: '
            f'{self.old_status or "-"} -> {self.new_status}'
        )


class Refund(models.Model):
    """Refund lifecycle for a verified payment."""

    refund_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    payment = models.ForeignKey(
        Payment, on_delete=models.PROTECT, related_name='refunds',
    )
    order = models.ForeignKey(
        'orders.Order', on_delete=models.PROTECT, related_name='refunds',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='refunds',
    )
    requested_amount = models.DecimalField(max_digits=10, decimal_places=2)
    approved_amount = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
    )
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=REFUND_STATUSES, default='requested')
    provider_refund_ref = models.CharField(max_length=200, blank=True)
    admin_notes = models.TextField(blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-requested_at']

    def __str__(self):
        return f'Refund {self.refund_id} ({self.get_status_display()})'
