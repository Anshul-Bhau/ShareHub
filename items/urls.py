from django.urls import path

from . import views

urlpatterns = [
    path('', views.landing, name='landing'),
    path('browse/', views.item_list, name='item_list'),
    path('my-items/', views.my_items, name='my_items'),
    path('items/add/', views.item_create, name='item_create'),
    path('items/<int:pk>/', views.item_detail, name='item_detail'),
    path('items/<int:pk>/edit/', views.item_edit, name='item_edit'),
    path('items/<int:pk>/delete/', views.item_delete, name='item_delete'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('requests/<int:pk>/cancel/', views.request_cancel, name='request_cancel'),
    path('requests/<int:pk>/extend/', views.request_extension, name='request_extension'),
    path('requests/<int:pk>/rate/', views.rate_borrower, name='rate_borrower'),
    path('requests/<int:pk>/<str:action>/', views.request_action, name='request_action'),
    path('extensions/<int:pk>/cancel/', views.cancel_extension, name='cancel_extension'),
    path('extensions/<int:pk>/<str:action>/', views.extension_action, name='extension_action'),
    path('issues/report/', views.report_issue, name='report_issue'),
    path('my-reports/', views.my_reports, name='my_reports'),
    path('manager/', views.manager_dashboard, name='manager_dashboard'),
    path('manager/issues/<int:pk>/', views.manager_issue_detail, name='manager_issue_detail'),
    path('manager/issues/<int:pk>/update/', views.manager_issue_update, name='manager_issue_update'),
    path('board/', views.board_list, name='board_list'),
    path('board/new/', views.board_create, name='board_create'),
    path('board/<int:pk>/', views.board_detail, name='board_detail'),
    path('board/<int:pk>/<str:action>/', views.board_status_action, name='board_status_action'),
    path('profile/', views.profile_view, name='profile'),
    path('accounts/signup/', views.signup_view, name='signup'),
]
