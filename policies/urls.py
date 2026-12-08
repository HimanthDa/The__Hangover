from django.urls import path

from . import views

app_name = 'policies'

urlpatterns = [
    path('<slug:slug>/', views.policy_detail, name='detail'),
]
