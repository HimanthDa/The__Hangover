from django.urls import path
from django.views.generic import RedirectView
from . import views

app_name = 'main'

urlpatterns = [
    path('', views.home, name='home'),
    path('about/', views.about, name='about'),
    path('contact/', views.contact, name='contact'),
    path('brand-story/', views.site_history, name='site_history'),
    path('drinks-and-wins-history/', RedirectView.as_view(pattern_name='main:site_history', permanent=True)),
    path('drink-history/', views.drink_history, name='drink_history'),
    path('wine-history/', views.wine_history, name='wine_history'),
    path('age-verify/', views.age_verify, name='age_verify'),
    path('newsletter-signup/', views.newsletter_signup,
         name='newsletter_signup'),
]
