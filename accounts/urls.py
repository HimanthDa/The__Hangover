from django.urls import path
from . import views
from . import api

app_name = 'accounts'

urlpatterns = [
    path('signup/', views.signup_view, name='signup'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('card-history/', views.card_history_view, name='card_history'),
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('dashboard/products/', views.dashboard_product_list,
         name='dashboard_products'),
    path('dashboard/products/add/', views.dashboard_product_add,
         name='dashboard_product_add'),
    path('dashboard/products/<int:product_id>/edit/',
         views.dashboard_product_edit, name='dashboard_product_edit'),
    path('account/', views.account_view, name='account'),
    path('settings/', views.settings_view, name='settings'),
    path('addresses/add/', views.add_address_view, name='add_address'),
    path('addresses/<int:address_id>/default/',
         views.set_default_address_view, name='set_default_address'),
    path('addresses/<int:address_id>/delete/',
         views.delete_address_view, name='delete_address'),

    # API endpoints for cross-server session sync
    path('api/profile/', api.user_profile_api, name='api_profile'),
    path('api/session-status/', api.session_status, name='api_session_status'),
]
