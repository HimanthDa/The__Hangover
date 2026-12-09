from django.urls import path

from . import views

app_name = 'payments'

urlpatterns = [
    path('pay/<uuid:payment_uuid>/', views.pay, name='pay'),
    path('pay/<uuid:payment_uuid>/check/', views.check_status, name='check_status'),
    path('pay/<uuid:payment_uuid>/verify/', views.submit_reference, name='submit_reference'),
    path('pay/<uuid:payment_uuid>/correct-reference/', views.correct_reference, name='correct_reference'),
    path('pay/<uuid:payment_uuid>/simulate/', views.simulate, name='simulate'),
    path('refund/<uuid:payment_uuid>/request/', views.request_refund_view, name='request_refund'),
    path('refunds/', views.refund_list, name='refunds'),
    path('history/', views.history, name='history'),
    path('webhook/', views.webhook, name='webhook'),
]
