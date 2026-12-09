from django.urls import path
from . import views

app_name = 'products'

urlpatterns = [
    path('', views.product_list, name='list'),
    path('category/<slug:category_slug>/', views.product_list, name='list_by_category'),
    path('product/<slug:slug>/', views.product_detail, name='detail'),
    path('autocomplete/', views.product_autocomplete, name='autocomplete'),
]

