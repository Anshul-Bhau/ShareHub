from django.urls import path

from . import views

urlpatterns = [
    path('', views.item_list, name='item_list'),
    path('items/add/', views.item_create, name='item_create'),
    path('items/<int:pk>/', views.item_detail, name='item_detail'),
    path('items/<int:pk>/edit/', views.item_edit, name='item_edit'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('requests/<int:pk>/<str:action>/', views.request_action, name='request_action'),
    path('profile/', views.profile_view, name='profile'),
    path('accounts/signup/', views.signup_view, name='signup'),
]
